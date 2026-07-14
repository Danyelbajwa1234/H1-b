"""CLI for FLAG ETA-9035 autofill."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from rich.console import Console

from flag_autofill.pipeline import run_pipeline

app = typer.Typer(
    name="flag-autofill",
    help="Secure FLAG.dol.gov ETA-9035E draft autofill (never final-submits).",
    add_completion=False,
)
console = Console()


@app.command()
def run(
    data: Optional[Path] = typer.Option(
        None,
        "--data",
        "-d",
        help="Path to LCA JSON file (defaults to configs setting).",
        exists=True,
        dir_okay=False,
        readable=True,
    ),
    form_url: Optional[str] = typer.Option(
        None,
        "--form-url",
        help="Only used with --reuse-form to reopen an existing draft URL.",
    ),
    reuse_form: bool = typer.Option(
        False,
        "--reuse-form",
        help="Allow reusing an already-open / --form-url draft (default: wait for a NEW form).",
    ),
    complete: bool = typer.Option(
        False,
        "--complete",
        help="Repair red sidebar sections with sample data, then optionally submit.",
    ),
    submit: bool = typer.Option(
        False,
        "--submit",
        help="Submit the application at the end (use with --complete).",
    ),
    validate_only: bool = typer.Option(
        False,
        "--validate-only",
        help="Load/validate/transform JSON only; do not open a browser.",
    ),
    save_each_section: bool = typer.Option(
        False,
        "--save-each-section",
        help="Attempt Save Draft after every section (slower).",
    ),
) -> None:
    """Fill ETA-9035 from JSON; waits for YOU to open a NEW form by default."""
    try:
        run_dir = run_pipeline(
            data_file=data,
            dry_run_validate_only=validate_only,
            save_each_section=save_each_section,
            form_url=form_url,
            complete=complete,
            submit=submit,
            require_new_form=not reuse_form,
        )
        console.print(f"[green]Success.[/green] Artifacts: {run_dir}")
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]Failed:[/red] {exc}")
        raise typer.Exit(code=1) from exc


@app.command("validate")
def validate_cmd(
    data: Optional[Path] = typer.Option(
        None,
        "--data",
        "-d",
        exists=True,
        dir_okay=False,
        readable=True,
    ),
) -> None:
    """Validate and transform LCA JSON without launching the browser."""
    run(
        data=data,
        form_url=None,
        reuse_form=False,
        complete=False,
        submit=False,
        validate_only=True,
        save_each_section=False,
    )


def main() -> None:
    app()


if __name__ == "__main__":
    main()
