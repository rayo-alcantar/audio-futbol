"""Creation tools entry point, local drafts and supported ZIP import."""

from __future__ import annotations

from pathlib import Path

from audiofutbol.data.creations import CreationLibrary, downloads_folder
from audiofutbol.domain.creations import Draft, TeamDraft, TournamentDraft
from audiofutbol.scenes.base import GameContext
from audiofutbol.scenes.creation_common import field, file_field, select
from audiofutbol.scenes.creation_teams import edit_team, new_team
from audiofutbol.scenes.creation_tournaments import edit_tournament, new_tournament, play_tournament


def choose_package(ctx: GameContext) -> Path | None:
    folder = downloads_folder()
    try:
        files = sorted(folder.glob("AudioFutbol-*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        files = []
    mode = select(ctx, "Importar sin descomprimir. Elige el ZIP del aporte", [
        *((path, path.name) for path in files[:8]),
        ("browse", "Buscar otro archivo ZIP"), ("path", "Escribir o pegar la ruta del ZIP"),
    ])
    if mode == "browse":
        return file_field(ctx, "zip", "Elige el ZIP del aporte")
    if mode == "path":
        value = field(ctx, "Ruta completa del ZIP", required=True, limit=1024)
        return Path(value.strip('"')) if value else None
    return mode if isinstance(mode, Path) else None


def _open(ctx: GameContext, library: CreationLibrary, draft: Draft) -> None:
    if isinstance(draft, TeamDraft):
        edit_team(ctx, library, draft)
    else:
        edit_tournament(ctx, library, draft)


def _choose_draft(ctx: GameContext, library: CreationLibrary) -> Draft | None:
    return select(ctx, "Elige un borrador", [
        (draft, f"{draft.name}. {'Equipo' if isinstance(draft, TeamDraft) else 'Torneo'}")
        for draft in reversed(list(library.drafts.values()))
    ])


def my_tournaments(ctx: GameContext) -> None:
    try:
        library = CreationLibrary(ctx.paths.saves_dir / "creaciones" / "biblioteca.json")
        entries = [(d, f"{d.name}. {len(d.teams)} de {d.team_count} participantes")
                   for d in library.drafts.values() if isinstance(d, TournamentDraft)]
        if not entries:
            ctx.ui.reader("Mis torneos", ["En Crear, elige Torneo o Importar un aporte ZIP. No descomprimas el archivo."])
            return
        draft = select(ctx, "Mis torneos. Elige uno para empezar una partida", entries)
        if draft:
            play_tournament(ctx, library, draft)
    except (OSError, ValueError, KeyError) as exc:
        ctx.ui.reader("No se pudo iniciar el torneo", [str(exc), "En Crear, elige Continuar un borrador para revisarlo."])


def run_creation_menu(ctx: GameContext) -> None:
    try:
        library = CreationLibrary(ctx.paths.saves_dir / "creaciones" / "biblioteca.json")
    except (OSError, ValueError) as exc:
        ctx.ui.speak(f"No se pudo leer tu biblioteca de creaciones. No se modificó. {exc}", interrupt=True)
        return
    while True:
        choice = select(ctx, "Crear. Los borradores se guardan al confirmar cada cambio", (
            ("team", "Equipo"), ("tournament", "Torneo"),
            ("draft", "Continuar un borrador"), ("import", "Importar un aporte ZIP"),
            ("remove", "Borrar un borrador"), ("help", "Cómo funciona Crear"),
        ))
        if choice is None:
            return
        try:
            draft = None
            if choice == "team":
                draft = new_team(ctx, library)
            elif choice == "tournament":
                draft = new_tournament(ctx, library)
            elif choice == "draft":
                draft = _choose_draft(ctx, library)
            elif choice == "import":
                path = choose_package(ctx)
                if path is not None:
                    draft = library.import_package(path)
                    ctx.ui.speak("Aporte importado como borrador nuevo. No cambió el catálogo oficial.")
            elif choice == "remove":
                selected = _choose_draft(ctx, library)
                if selected is not None and ctx.ui.confirm(f"¿Borrar el borrador {selected.name}?"):
                    library.remove(selected)
                    ctx.ui.speak("Borrador borrado. Los ZIP ya exportados siguen en su carpeta.")
            else:
                ctx.ui.reader("Cómo funciona Crear", [
                    "Elige Equipo para empezar un plantel nuevo o actualizar una plantilla oficial sin modificarla.",
                    "Puedes añadir jugadores uno por uno o importar el CSV de un solo equipo.",
                    "En Elegir dónde juega puedes proponer un cupo para probarlo en una competición existente.",
                    "Elige Torneo para definir las reglas y seleccionar equipos del catálogo o de tus borradores listos.",
                    "En un torneo de grupos puedes sortearlos con bombos, armarlos a mano o aplicar una plantilla de formato.",
                    "Para jugar y guardar, elige Nuevo juego, Mis torneos. No hace falta exportar ni volver a importar.",
                    "Al iniciar una competición puedes usar tus plantillas actualizadas. Las partidas anteriores conservan sus jugadores.",
                    "Prueba el resultado en un partido o simula un torneo. Las pruebas no tocan las partidas oficiales.",
                    "Al exportar se crea un ZIP en Descargas. Puedes compartirlo o abrir el formulario de GitHub.",
                ])
            if draft is not None:
                _open(ctx, library, draft)
        except (OSError, ValueError) as exc:
            ctx.ui.speak(f"No se pudo completar la acción. {exc}", interrupt=True)
