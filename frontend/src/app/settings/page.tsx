"use client";

import * as React from "react";
import Link from "next/link";
import { Loader2, Settings as SettingsIcon, ShieldCheck, Users } from "lucide-react";

import { api, ApiError } from "@/lib/api";
import { setWorkspaceId } from "@/lib/workspace";
import type { MeResponse, WorkspaceMemberEntry, WorkspaceRole } from "@/lib/types";
import { PageHeader, SectionHeader } from "@/components/ui/page-header";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { ThemeToggle } from "@/components/theme/theme-toggle";
import { EmptyState, ErrorState, LoadingState, Alert } from "@/components/ui/feedback";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusDot } from "@/components/ui/status-badge";

const ROLE_LABELS: Record<WorkspaceRole, string> = {
  owner: "Owner",
  admin: "Admin",
  editor: "Editor",
  viewer: "Viewer",
};

const ASSIGNABLE_ROLES: WorkspaceRole[] = ["admin", "editor", "viewer"];

export default function SettingsPage() {
  const [me, setMe] = React.useState<MeResponse | null>(null);
  const [name, setName] = React.useState("");
  const [saving, setSaving] = React.useState(false);
  const [notice, setNotice] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);

  const [members, setMembers] = React.useState<WorkspaceMemberEntry[] | null>(null);
  const [membersError, setMembersError] = React.useState<string | null>(null);
  const [updatingMember, setUpdatingMember] = React.useState<string | null>(null);

  const current = me?.workspaces.find(
    (workspace) => workspace.id === me.current_workspace_id,
  );

  React.useEffect(() => {
    let alive = true;
    api
      .getMe()
      .then((response) => {
        if (!alive) return;
        setMe(response);
        setName(response.display_name ?? "");
      })
      .catch((err) => {
        if (alive)
          setError(
            err instanceof ApiError ? err.friendlyMessage : "Couldn't load your account.",
          );
      });
    return () => {
      alive = false;
    };
  }, []);

  React.useEffect(() => {
    if (!me?.authenticated || !me.current_workspace_id) return;
    let alive = true;
    setMembers(null);
    setMembersError(null);
    api
      .listWorkspaceMembers(me.current_workspace_id)
      .then((list) => alive && setMembers(list))
      .catch((err) => {
        if (!alive) return;
        setMembers([]);
        setMembersError(
          err instanceof ApiError
            ? err.friendlyMessage
            : "Members couldn't be loaded for this workspace.",
        );
      });
    return () => {
      alive = false;
    };
  }, [me?.authenticated, me?.current_workspace_id]);

  async function handleSave(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      const updated = await api.updateProfile(name.trim());
      setMe(updated);
      setName(updated.display_name ?? "");
      setNotice("Profile updated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.friendlyMessage : "Couldn't save your profile.");
    } finally {
      setSaving(false);
    }
  }

  async function changeRole(member: WorkspaceMemberEntry, role: WorkspaceRole) {
    if (!me?.current_workspace_id) return;
    setUpdatingMember(member.user_id);
    setMembersError(null);
    try {
      const updated = await api.updateWorkspaceMember(
        me.current_workspace_id,
        member.user_id,
        role,
      );
      setMembers((list) =>
        list?.map((entry) => (entry.user_id === updated.user_id ? updated : entry)) ?? null,
      );
    } catch (err) {
      setMembersError(
        err instanceof ApiError ? err.friendlyMessage : "The role couldn't be changed.",
      );
    } finally {
      setUpdatingMember(null);
    }
  }

  if (!me && !error) {
    return (
      <div
        className="mx-auto w-full max-w-4xl space-y-4 px-5 py-10 sm:px-6 lg:px-10"
        aria-busy="true"
      >
        <Skeleton className="h-8 w-40" />
        <Skeleton className="h-4 w-72" />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-52 w-full" />
      </div>
    );
  }

  if (!me?.authenticated) {
    return (
      <div className="mx-auto w-full max-w-4xl px-5 py-8 sm:px-6 lg:px-10 lg:py-10">
        <PageHeader
          eyebrow="Account"
          title="Settings"
          description="Your profile, workspace and appearance."
        />
        <EmptyState
          className="mt-8"
          icon={<SettingsIcon aria-hidden />}
          title="Sign in to manage your account"
          description={
            error ?? "Authentication is not configured for this local session."
          }
          action={
            <Link
              href="/login"
              className="text-sm font-medium text-accent underline-offset-4 hover:underline"
            >
              Go to sign in
            </Link>
          }
        />
      </div>
    );
  }

  const canManage = current?.role === "owner" || current?.role === "admin";

  return (
    <div className="mx-auto w-full max-w-4xl px-5 py-8 sm:px-6 lg:px-10 lg:py-10">
      <PageHeader
        eyebrow="Account"
        title="Settings"
        description="Your profile, the workspace you're in, and how Souly looks."
      />

      {notice ? (
        <div className="mt-6">
          <Alert tone="success">{notice}</Alert>
        </div>
      ) : null}
      {error ? (
        <ErrorState className="mt-6" title="Something went wrong" description={error} />
      ) : null}

      <div className="mt-8 space-y-6">
        {/* Profile */}
        <Card aria-labelledby="profile-heading" className="p-5 sm:p-6">
          <SectionHeader
            title="Profile"
            description={`Signed in as ${me.email ?? "your account"}.`}
            action={
              <span className="flex items-center gap-1.5 text-[11px] text-subtle-foreground">
                <StatusDot tone="success" />
                Authenticated
              </span>
            }
          />
          <form onSubmit={handleSave} className="mt-5 max-w-md space-y-3">
            <div className="space-y-1.5">
              <label htmlFor="settings-name" className="text-xs font-medium text-foreground">
                Display name
              </label>
              <Input
                id="settings-name"
                value={name}
                onChange={(event) => setName(event.target.value)}
                maxLength={255}
                placeholder="How should we address you?"
              />
            </div>
            <div className="space-y-1.5">
              <label htmlFor="settings-email" className="text-xs font-medium text-foreground">
                Email
              </label>
              <Input id="settings-email" value={me.email ?? ""} readOnly disabled />
              <p className="text-[11px] text-subtle-foreground">
                Your email is managed by your sign-in provider and can&apos;t be changed here.
              </p>
            </div>
            <Button type="submit" size="sm" loading={saving} disabled={!name.trim()}>
              Save profile
            </Button>
          </form>
        </Card>

        {/* Appearance */}
        <Card aria-labelledby="appearance-heading" className="p-5 sm:p-6">
          <SectionHeader
            title="Appearance"
            description="Souly follows your system theme by default. Your choice is remembered on this device."
            action={<ThemeToggle />}
          />
        </Card>

        {/* Workspace */}
        <Card aria-labelledby="workspace-heading" className="p-5 sm:p-6">
          <SectionHeader
            title="Workspace"
            description="Datasets, reports and conversations are isolated to the workspace you select."
          />
          <ul className="mt-4 divide-y divide-border/70 overflow-hidden rounded-control border border-border">
            {me.workspaces.map((workspace) => {
              const isCurrent = workspace.id === current?.id;
              return (
                <li
                  key={workspace.id}
                  className="flex flex-wrap items-center justify-between gap-3 px-4 py-3"
                >
                  <div className="min-w-0">
                    <p className="flex items-center gap-2 truncate text-[13px] font-medium">
                      {workspace.name}
                      {isCurrent ? <StatusDot tone="success" /> : null}
                    </p>
                    <p className="mt-0.5 truncate font-mono text-[11px] text-subtle-foreground">
                      {workspace.slug}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-3">
                    <span className="rounded-full border border-border bg-surface-muted px-2 py-0.5 text-[11px] font-medium text-muted-foreground">
                      {ROLE_LABELS[workspace.role]}
                    </span>
                    {isCurrent ? (
                      <span className="text-[11px] font-medium text-success">Current</span>
                    ) : (
                      <button
                        type="button"
                        onClick={() => {
                          setWorkspaceId(workspace.id);
                          window.location.reload();
                        }}
                        className="rounded-sm text-xs font-medium text-accent underline-offset-4 hover:underline"
                      >
                        Switch
                      </button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </Card>

        {/* Members */}
        <Card aria-labelledby="members-heading" className="p-5 sm:p-6">
          <SectionHeader
            title="Members"
            description={
              current
                ? `People with access to ${current.name}. Roles are enforced by the server.`
                : "People with access to this workspace."
            }
            action={
              <span className="flex items-center gap-1.5 text-[11px] text-subtle-foreground">
                <Users className="size-3.5" aria-hidden />
                {members === null ? "…" : members.length}
              </span>
            }
          />
          {membersError ? (
            <Alert tone="warning" className="mt-4" title="Member list unavailable">
              {membersError}
            </Alert>
          ) : members === null ? (
            <LoadingState className="mt-4" label="Loading members" rows={2} />
          ) : members.length === 0 ? (
            <EmptyState
              compact
              className="mt-4"
              title="No members listed"
              description="The workspace API returned no members for this workspace."
            />
          ) : (
            <ul className="mt-4 divide-y divide-border/70 overflow-hidden rounded-control border border-border">
              {members.map((member) => {
                const isOwner = member.role === "owner";
                const editable = canManage && !isOwner && member.user_id !== me.id;
                return (
                  <li
                    key={member.user_id}
                    className="flex flex-wrap items-center justify-between gap-3 px-4 py-3"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-[13px] font-medium">
                        {member.display_name || member.email}
                        {member.user_id === me.id ? (
                          <span className="ml-2 text-[11px] font-normal text-subtle-foreground">
                            You
                          </span>
                        ) : null}
                      </p>
                      <p className="mt-0.5 truncate text-[11px] text-muted-foreground">
                        {member.email}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      {editable ? (
                        <>
                          <label
                            htmlFor={`member-role-${member.user_id}`}
                            className="sr-only"
                          >
                            Role for {member.email}
                          </label>
                          <Select
                            id={`member-role-${member.user_id}`}
                            value={member.role}
                            disabled={updatingMember === member.user_id}
                            onChange={(event) =>
                              void changeRole(
                                member,
                                event.target.value as WorkspaceRole,
                              )
                            }
                            wrapperClassName="w-32"
                            className="h-8 text-xs"
                          >
                            {ASSIGNABLE_ROLES.map((role) => (
                              <option key={role} value={role}>
                                {ROLE_LABELS[role]}
                              </option>
                            ))}
                            {ASSIGNABLE_ROLES.includes(member.role) ? null : (
                              <option value={member.role}>{ROLE_LABELS[member.role]}</option>
                            )}
                          </Select>
                          {updatingMember === member.user_id ? (
                            <Loader2 className="size-3.5 animate-spin text-subtle-foreground" aria-hidden />
                          ) : null}
                        </>
                      ) : (
                        <span className="rounded-full border border-border bg-surface-muted px-2 py-0.5 text-[11px] font-medium text-muted-foreground">
                          {ROLE_LABELS[member.role]}
                        </span>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
          <p className="mt-3 text-[11px] leading-5 text-subtle-foreground">
            Invitations aren&apos;t available in this build. New members join through the
            workspace API — no fake invite controls are shown here.
          </p>
        </Card>

        {/* Account & security */}
        <Card aria-labelledby="security-heading" className="p-5 sm:p-6">
          <SectionHeader
            title="Account & security"
            description="Sessions are issued by Souly, kept in secure HttpOnly cookies and verified on every request."
            action={<ShieldCheck className="size-4 text-subtle-foreground" aria-hidden />}
          />
          <dl className="mt-4 grid gap-4 sm:grid-cols-2">
            <div>
              <dt className="text-[11px] uppercase tracking-[0.08em] text-subtle-foreground">
                Sign-in method
              </dt>
              <dd className="mt-1 text-[13px]">Email and password</dd>
            </div>
            <div>
              <dt className="text-[11px] uppercase tracking-[0.08em] text-subtle-foreground">
                Session
              </dt>
              <dd className="mt-1 text-[13px]">Managed by the server-side BFF</dd>
            </div>
          </dl>
          <div className="mt-4 flex flex-wrap gap-2">
            <Link href="/forgot-password">
              <Button variant="outline" size="sm">
                Reset password
              </Button>
            </Link>
            <Link href="/help">
              <Button variant="ghost" size="sm">
                Help &amp; support
              </Button>
            </Link>
          </div>
          <p className="mt-3 text-[11px] leading-5 text-subtle-foreground">
            Signing out is available from the account menu in the top bar.
          </p>
        </Card>
      </div>
    </div>
  );
}
