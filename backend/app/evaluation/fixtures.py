"""Fixture registry: manifests, provenance, hashing and ingestion.

Fixtures are the ground truth for every oracle, so they are content-addressed:
``manifest.json`` records a SHA-256 and row count for every file, and the
registry refuses to run when the bytes on disk no longer match. That makes an
"expected value" provably tied to the data it was computed from.

Ingestion always goes through the production ``DatasetIngestionService`` (and
therefore production profiling, type inference and table naming). Multi-dataset
fixtures are assembled into a real ``DataModel`` with accepted relationships --
the same rows the product's cross-table path reads.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.models import DataModel, DataModelTable, DataRelationship, Dataset
from app.services.ingestion_service import DatasetIngestionService

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures"
MANIFEST_PATH = FIXTURE_DIR / "manifest.json"


class FixtureIntegrityError(RuntimeError):
    """Raised when fixture bytes or row counts no longer match the manifest."""


@dataclass(frozen=True)
class FixtureFile:
    name: str
    relative_path: str
    rows: int
    sha256: str

    def read_bytes(self) -> bytes:
        return (FIXTURE_DIR / self.relative_path).read_bytes()


@dataclass(frozen=True)
class FixtureRelationship:
    source: str
    source_column: str
    target: str
    target_column: str
    cardinality: str = "many_to_one"


@dataclass(frozen=True)
class FixtureDefinition:
    ref: str
    kind: str
    files: list[FixtureFile]
    provenance: dict[str, Any] = field(default_factory=dict)
    anchor: str | None = None
    relationships: list[FixtureRelationship] = field(default_factory=list)

    def file(self, name: str) -> FixtureFile:
        for candidate in self.files:
            if candidate.name == name:
                return candidate
        raise KeyError(f"Fixture '{self.ref}' has no file '{name}'")


@dataclass(frozen=True)
class FixtureManifest:
    schema_version: int
    ingestion_support: dict[str, Any]
    fixtures: dict[str, FixtureDefinition]

    def get(self, ref: str) -> FixtureDefinition:
        try:
            return self.fixtures[ref]
        except KeyError as exc:
            raise KeyError(
                f"Unknown fixture reference '{ref}'. Known: {', '.join(sorted(self.fixtures))}"
            ) from exc


def load_manifest() -> FixtureManifest:
    raw = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    fixtures: dict[str, FixtureDefinition] = {}
    for ref, entry in raw["fixtures"].items():
        fixtures[ref] = FixtureDefinition(
            ref=ref,
            kind=entry["kind"],
            files=[
                FixtureFile(
                    name=name,
                    relative_path=item["path"],
                    rows=int(item["rows"]),
                    sha256=item["sha256"],
                )
                for name, item in entry["files"].items()
            ],
            provenance=entry.get("provenance", {}),
            anchor=entry.get("anchor"),
            relationships=[
                FixtureRelationship(**relationship)
                for relationship in entry.get("relationships", [])
            ],
        )
    return FixtureManifest(
        schema_version=int(raw["schema_version"]),
        ingestion_support=raw.get("ingestion_support", {}),
        fixtures=fixtures,
    )


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def count_csv_rows(path: Path) -> int:
    lines = [line for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    return max(0, len(lines) - 1)


def verify_fixtures(manifest: FixtureManifest | None = None) -> list[str]:
    """Return human-readable integrity problems (empty list means clean)."""
    manifest = manifest or load_manifest()
    problems: list[str] = []
    for definition in manifest.fixtures.values():
        for fixture_file in definition.files:
            path = FIXTURE_DIR / fixture_file.relative_path
            if not path.exists():
                problems.append(f"{definition.ref}/{fixture_file.name}: file is missing ({path})")
                continue
            actual_hash = file_sha256(path)
            if actual_hash != fixture_file.sha256:
                problems.append(
                    f"{definition.ref}/{fixture_file.name}: sha256 mismatch "
                    f"(manifest {fixture_file.sha256[:12]}…, file {actual_hash[:12]}…)"
                )
            if path.suffix.lower() == ".csv":
                actual_rows = count_csv_rows(path)
                if actual_rows != fixture_file.rows:
                    problems.append(
                        f"{definition.ref}/{fixture_file.name}: row count mismatch "
                        f"(manifest {fixture_file.rows}, file {actual_rows})"
                    )
    return problems


@dataclass
class FixtureInstance:
    definition: FixtureDefinition
    datasets: dict[str, Dataset]
    model: DataModel | None = None

    def dataset(self, name: str | None = None) -> Dataset:
        key = name or self.definition.anchor or next(iter(self.datasets))
        return self.datasets[key]


class FixtureRegistry:
    """Ingests each fixture once per evaluation session and caches the rows.

    Cache lifetime is the caller's: one registry per CLI run, or one per pytest
    session, so a 60-case suite ingests its fixtures once instead of 60 times.
    """

    def __init__(self, db: Session, manifest: FixtureManifest | None = None) -> None:
        self.db = db
        self.manifest = manifest or load_manifest()
        self._instances: dict[str, FixtureInstance] = {}
        self._models: dict[str, DataModel] = {}

    def instance(self, ref: str) -> FixtureInstance:
        if ref in self._instances:
            return self._instances[ref]
        definition = self.manifest.get(ref)
        ingestion = DatasetIngestionService(self.db)
        datasets: dict[str, Dataset] = {}
        for fixture_file in definition.files:
            datasets[fixture_file.name] = ingestion.ingest(
                fixture_file.name, fixture_file.read_bytes()
            )
        instance = FixtureInstance(definition=definition, datasets=datasets)
        self._instances[ref] = instance
        return instance

    def model(self, ref: str) -> DataModel:
        """Build (once) a DataModel with accepted relationships for a multi fixture."""
        if ref in self._models:
            return self._models[ref]
        instance = self.instance(ref)
        definition = instance.definition
        if definition.kind != "multi":
            raise ValueError(f"Fixture '{ref}' is not a multi-dataset fixture")

        model = DataModel(name=f"eval model {ref}", description="Evaluation fixture model")
        self.db.add(model)
        self.db.flush()
        for dataset in instance.datasets.values():
            self.db.add(DataModelTable(data_model_id=model.id, dataset_id=dataset.id))
        self.db.flush()

        for relationship in definition.relationships:
            source = instance.datasets[relationship.source]
            target = instance.datasets[relationship.target]
            self.db.add(
                DataRelationship(
                    data_model_id=model.id,
                    source_dataset_id=source.id,
                    source_column_name=relationship.source_column,
                    target_dataset_id=target.id,
                    target_column_name=relationship.target_column,
                    status="accepted",
                    relationship_type=relationship.cardinality,
                    join_type="left",
                    confidence=1.0,
                    reasons=["Evaluation fixture relationship (declared, not detected)."],
                    provenance={"source": "app/evaluation/fixtures/manifest.json"},
                )
            )
        self.db.commit()
        self.db.refresh(model)
        self._models[ref] = model
        instance.model = model
        return model
