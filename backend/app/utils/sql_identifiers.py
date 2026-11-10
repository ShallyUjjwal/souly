def quote_identifier(identifier: str) -> str:
    """Quotes a SQL identifier for safe interpolation into generated SQL.

    Every table_name/column_name passed here is always system-generated (a
    uuid-suffixed prefix) or produced by our own [a-z0-9_]-only column
    normalizer -- never raw user input -- so this is defense in depth, not a
    defense against untrusted identifiers.
    """
    return '"' + identifier.replace('"', '""') + '"'
