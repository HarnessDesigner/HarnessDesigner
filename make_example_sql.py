"""Write harness_designer/database/example_project.sql from a database that holds the "Example" project.

    python make_example_sql.py DOWNLOADED [--database PATH] [--name "Example"]

DOWNLOADED is the parts database as it was downloaded, before the example was put into it: make_example_project.py leaves
one next to the database it writes (harness_designer.db.before-example-project-<time>.bak). The script holds the
project's rows, and what was added to or changed in the parts the project uses. Harness Designer runs it once, right after
it has downloaded the parts database (harness_designer/database/example_project.py). Run this again whenever the example
project or its parts change. Close Harness Designer first.
"""
import argparse
import math
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, 'harness_designer', 'database', 'example_project.sql')
MODELS = os.path.join(HERE, 'harness_designer', 'models')
# catalog tables that record what happened on one computer, not what a part is
LOCAL_TABLES = ('projects', 'resource_state', 'settings')
ROWS_PER_INSERT = 200


def literal(value: object) -> str:
    """One value as SQL. A file path of this computer is refused: it would mean nothing on another one."""
    if value is None:
        return 'NULL'

    if isinstance(value, bytes):
        return f"X'{value.hex()}'"

    if isinstance(value, str):
        if value[1:3] == ':\\':
            sys.exit(f'this is a file only this computer has: {value}')

        return "'" + value.replace("'", "''") + "'"

    if isinstance(value, float) and not math.isfinite(value):
        sys.exit(f'this value has no SQL form: {value}')

    return repr(value)


def value_sql(table: str, column: str, value: object) -> str:
    """A column's value as SQL: one of the application's own models is named, the application fills in where it is."""
    if table == 'models3d' and column == 'path' and '://' not in value:
        name = os.path.basename(value)
        if not os.path.isfile(os.path.join(MODELS, name)):
            sys.exit(f'this model is a file only this computer has: {value}')

        return f'generic_model({literal(name)})'

    return literal(value)


def tables(con: sqlite3.Connection) -> list[str]:
    sql = "SELECT name FROM main.sqlite_master WHERE type = 'table' AND substr(name, 1, 7) != 'sqlite_' ORDER BY name"
    return [row[0] for row in con.execute(sql)]


def columns(con: sqlite3.Connection, schema: str, table: str) -> list[str]:
    return [row[1] for row in con.execute(f'PRAGMA {schema}.table_info("{table}")')]


def quoted(names: list[str]) -> str:
    return ', '.join(f'"{name}"' for name in names)


def ids_in(row: tuple) -> set[bytes]:
    """The row ids a row holds: its own and those it points at (not the all zero "nothing")."""
    return {value for value in row if isinstance(value, bytes) and len(value) == 16 and any(value)}


def inserts(table: str, names: list[str], rows: list[tuple]) -> list[str]:
    statements = []
    for start in range(0, len(rows), ROWS_PER_INSERT):
        lines = []
        for row in rows[start:start + ROWS_PER_INSERT]:
            lines.append('(' + ', '.join(value_sql(table, name, value) for name, value in zip(names, row)) + ')')

        statements.append(f'INSERT INTO {table} ({quoted(names)}) VALUES\n' + ',\n'.join(lines) + ';')

    return statements


def catalog_changes(con: sqlite3.Connection) -> list[tuple[str, list[str], tuple, tuple | None]]:
    """Every catalog row added or changed since the download: (table, column names, row now, row then or None)."""
    found = []
    for table in tables(con):
        if table.startswith('pjt_') or table in LOCAL_TABLES:
            continue

        names = columns(con, 'main', table)
        if names != columns(con, 'downloaded', table):
            sys.exit(f'{table}: the two databases do not have the same columns')

        listed = quoted(names)
        now = con.execute(f'SELECT {listed} FROM main.{table} EXCEPT SELECT {listed} FROM downloaded.{table}').fetchall()
        if not now:
            continue

        if names[0] != 'id':
            sys.exit(f'{table}: its rows changed and it is not keyed by "id"')

        then = {row[0]: row for row in
                con.execute(f'SELECT {listed} FROM downloaded.{table} EXCEPT SELECT {listed} FROM main.{table}')}
        found.extend((table, names, row, then.get(row[0])) for row in sorted(now))

    return found


def named_by_project(con: sqlite3.Connection, ids: set[bytes]) -> set[bytes]:
    """The ids the project reaches through catalog rows, whether or not those rows changed since the download.

    A part whose own row is as downloaded still names its model, and the model row may be the one that changed.
    """
    catalog = {}
    for table in tables(con):
        names = columns(con, 'main', table)
        if not table.startswith('pjt_') and table not in LOCAL_TABLES and names[0] == 'id':
            catalog[table] = names

    wanted = set(ids)
    unread = set(ids)
    while unread:
        batch = list(unread)[:500]
        unread.difference_update(batch)
        marks = ', '.join('?' * len(batch))
        for table, names in catalog.items():
            where = f'"id" IN ({marks})'
            values = batch
            if table == 'cavities':
                where += f' OR "housing_id" IN ({marks})'
                values = batch + batch

            for row in con.execute(f'SELECT {quoted(names)} FROM main.{table} WHERE {where}', values):
                found = ids_in(row) - wanted
                wanted |= found
                unread |= found

    return wanted


def used_by_project(changes: list, wanted: set[bytes]) -> tuple[list, list]:
    """Split the changes into those the project points at, directly or through another one, and the rest."""
    kept = []
    rest = list(changes)
    found = True
    while found:
        found = False
        for change in list(rest):
            table, names, row, _ = change
            if row[0] in wanted or (table == 'cavities' and row[names.index('housing_id')] in wanted):
                kept.append(change)
                rest.remove(change)
                wanted |= ids_in(row)
                found = True

    kept.sort(key=change_order)
    return kept, rest


def change_order(change: tuple) -> tuple[str, bytes]:
    return change[0], change[2][0]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('downloaded', help='the parts database as downloaded, before the example was added')
    parser.add_argument('--database',
                        default=os.path.join(os.environ.get('APPDATA', ''), 'HarnessDesigner', 'harness_designer.db'))
    parser.add_argument('--name', default='Example')
    args = parser.parse_args()

    for path in (args.database, args.downloaded):
        if not os.path.isfile(path):
            sys.exit(f'there is no database at {path}')

    con = sqlite3.connect(args.database)
    con.execute('PRAGMA query_only = ON')
    con.execute('ATTACH DATABASE ? AS downloaded', (args.downloaded,))

    found = con.execute('SELECT id FROM main.projects WHERE name = ?', (args.name,)).fetchall()
    if len(found) != 1:
        sys.exit(f'{len(found)} projects named "{args.name}" in {args.database}')

    project_id = found[0][0]
    prefix = project_id.to_bytes(3, 'big')     # every row of a project carries the project in its id

    names = columns(con, 'main', 'projects')
    row = con.execute(f'SELECT {quoted(names)} FROM main.projects WHERE id = ?', (project_id,)).fetchone()
    project = inserts('projects', names, [row])
    wanted = ids_in(row)
    counts = {}
    for table in tables(con):
        if not table.startswith('pjt_'):
            continue

        names = columns(con, 'main', table)
        rows = con.execute(f'SELECT {quoted(names)} FROM main.{table} WHERE substr("id", 1, 3) = ? ORDER BY "id"',
                           (prefix,)).fetchall()
        if not rows:
            continue

        counts[table] = len(rows)
        project.extend(inserts(table, names, rows))
        for row in rows:
            wanted |= ids_in(row)

    kept, rest = used_by_project(catalog_changes(con), named_by_project(con, wanted))
    added = {}
    updates = []
    for table, names, row, then in kept:
        if then is None:
            added.setdefault((table, tuple(names)), []).append(row)
            continue

        changed = [f'"{name}" = {value_sql(table, name, now)}' for name, now, was in zip(names, row, then) if now != was]
        updates.append(f'UPDATE {table} SET {", ".join(changed)} WHERE "id" = {literal(row[0])};')

    parts = []
    for (table, names), rows in added.items():
        parts.extend(inserts(table, list(names), rows))

    con.close()

    text = '\n'.join([
        f'-- The "{args.name}" project of Harness Designer. Written by make_example_sql.py: do not edit it by hand.',
        '-- Run once by harness_designer/database/example_project.py, right after the parts database is downloaded.',
        'BEGIN IMMEDIATE;', '',
        '-- parts: what the project needs that the downloaded database does not have', *parts, *updates, '',
        '-- the project', *project, '',
        'COMMIT;', ''])

    with open(SCRIPT, 'w', encoding='utf-8', newline='\n') as file:
        file.write(text)

    print(f'{SCRIPT}: {len(text) / 1024:.0f} KB')
    print(f'parts: {sum(len(rows) for rows in added.values())} rows added, {len(updates)} changed')
    for (table, _), rows in added.items():
        print(f'    {table}: {len(rows)} added')

    for table in sorted({change[0] for change in kept if change[3] is not None}):
        print(f'    {table}: {sum(c[0] == table and c[3] is not None for c in kept)} changed')

    print(f'project: {sum(counts.values())} rows in {len(counts)} tables')
    if rest:
        print(f'left out, not used by the project: {len(rest)} changed part rows')
        for table in sorted({change[0] for change in rest}):
            print(f'    {table}: {sum(change[0] == table for change in rest)}')


if __name__ == '__main__':
    main()
