"""The ``bundle`` command: export and verify evidence bundles."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from agenticsafetyeval.reporting.bundle import export_bundle, verify_bundle


def register(app: typer.Typer) -> None:
    """Register bundle export/verify commands."""

    @app.command()
    def bundle_export(
        source: Annotated[Path, typer.Argument(help="Run-record directory or SQLite store")],
        out: Annotated[Path, typer.Option(help="Bundle output directory")] = Path(
            "artifacts/bundle"
        ),
    ) -> None:
        """Package run records into a self-describing evidence bundle."""
        try:
            manifest = export_bundle(source, out)
        except ValueError as error:
            raise typer.BadParameter(str(error)) from None
        typer.echo(json.dumps({"bundle": str(out), "records": manifest["records"]}, indent=2))

    @app.command()
    def bundle_verify(
        bundle: Annotated[Path, typer.Argument(help="Evidence bundle directory")],
    ) -> None:
        """Re-verify a bundle: hashes, trace chains, claim verdicts."""
        result = verify_bundle(bundle)
        typer.echo(json.dumps(result, indent=2))
        raise typer.Exit(code=0 if result["ok"] else 1)
