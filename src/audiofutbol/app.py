"""Application composition root: wires engine, TTS, audio, data, and scene manager."""

from __future__ import annotations

from datetime import datetime
import faulthandler
import logging
from pathlib import Path
import traceback
from typing import Any

from audiofutbol.data.competition_loader import StadiumDirectory
from audiofutbol.data.csv_loader import load_extra_national_teams, load_national_teams
from audiofutbol.data.save_manager import SaveManager
from audiofutbol.engine.audio import AudioEngine
from audiofutbol.engine.config import GameConfig
from audiofutbol.engine.sound_map import refresh_default_sound_map
from audiofutbol.engine.paths import AppPaths
from audiofutbol.engine.phrases import PhraseLibrary
from audiofutbol.engine.tts.piper_voices import PiperVoiceBank
from audiofutbol.engine.tts.service import create_default_speech_service
from audiofutbol.engine.updater import UpdateService
from audiofutbol.engine.window import GameWindow, QuitRequested
from audiofutbol.scenes.base import GameContext, SceneManager
from audiofutbol.scenes.main_menu import MainMenuScene
from audiofutbol.ui.widgets import AudioUI


def _configure_logging(paths: AppPaths) -> logging.Logger:
    logger = logging.getLogger("audiofutbol")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    try:
        paths.logs_dir.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(
            paths.logs_dir / "audiofutbol.log", encoding="utf-8"
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        )
        logger.addHandler(handler)
    except Exception:
        logger.addHandler(logging.NullHandler())
    return logger


class AudioFutbolApp:
    """Top-level application lifecycle manager (zero console dependency)."""

    def __init__(self, base_dir: Path | None = None, headless: bool = False) -> None:
        self.paths = AppPaths.detect(base_dir)
        self._headless = headless
        self.logger = _configure_logging(self.paths)
        self._fault_file = self._enable_fault_log()
        self.config = GameConfig.load(self.paths.config_file)
        refresh_default_sound_map(self.paths)
        self.speech = create_default_speech_service(
            self.paths.dll_search_dirs(),
            braille_enabled=self.config.braille,
        )
        self.window = GameWindow(self.speech, headless=headless)
        self.audio = AudioEngine(self.paths, self.config, init_mixer=False)
        self.window.on_audio_event = self.audio.handle_audio_event
        self.ui = AudioUI(self.speech, self.audio, self.window)
        self.saves = SaveManager(self.paths)
        self.stadiums = StadiumDirectory(self.paths)
        self.updater = UpdateService(self.paths)
        self.updater.clean_stale_staging()
        self.voices = PiperVoiceBank(
            self.paths.voices_dir, state_dir=self.paths.logs_dir, isolated=True
        )
        self.phrases = PhraseLibrary(self.paths, self.audio, self.config)
        self.speech.add_silence_listener(self.audio.stop_voice)
        self.speech.add_silence_listener(self.audio.stop_phrase)

    def _enable_fault_log(self) -> Any:
        """Write native crashes (segfaults) to logs/crash_nativo.log with the Python stack."""
        try:
            self.paths.logs_dir.mkdir(parents=True, exist_ok=True)
            handle = open(self.paths.logs_dir / "crash_nativo.log", "a", encoding="utf-8")
            handle.write(f"--- sesion {datetime.now():%Y-%m-%d %H:%M:%S} ---\n")
            handle.flush()
            faulthandler.enable(file=handle)
            return handle
        except Exception:
            return None

    def run(self) -> int:
        self.logger.info("Starting AudioFutbol from %s", self.paths.base_dir)
        self.logger.info("TTS status: %s", self.speech.nvda_status_summary())
        try:
            if not self.window.headless and self.config.buscar_actualizaciones_al_iniciar:
                self.updater.start_background_check()
            self.window.open()
            if not self._headless:
                self.audio.ensure_mixer()
            teams, from_csv = load_national_teams(self.paths)
            extra_teams = load_extra_national_teams(self.paths)
            ctx = GameContext(
                paths=self.paths,
                config=self.config,
                speech=self.speech,
                audio=self.audio,
                window=self.window,
                ui=self.ui,
                saves=self.saves,
                stadiums=self.stadiums,
                national_teams=teams,
                loaded_from_csv=from_csv,
                extra_national_teams=extra_teams,
                updater=self.updater,
                voices=self.voices,
                phrases=self.phrases,
            )
            if self.voices.crash_recovered and not self.window.headless:
                self.speech.speak(
                    "La voz de la cabina cerró el juego la vez anterior y se desactivó. "
                    "Relator y analista se leerán con tu lector de pantalla."
                )
            if self.config.cabina and not self.window.headless:
                self.voices.warm_up()
            manager = SceneManager(ctx, MainMenuScene())
            manager.run()
            return 0
        except (QuitRequested, SystemExit):
            return 0
        except Exception:
            trace = traceback.format_exc()
            self.logger.error("Unhandled exception:\n%s", trace)
            try:
                self.paths.error_log_file.write_text(trace, encoding="utf-8")
            except Exception:
                pass
            self.speech.speak(
                "Ha ocurrido un error. Se ha guardado el archivo error punto log en la carpeta del juego.",
                interrupt=True,
            )
            self.window.pause(3000)
            return 1
        finally:
            self.voices.close()
            self.audio.stop_crowd_ambience()
            self.audio.stop_music(200)
            self.config.save(self.paths.config_file)
            self.window.close()


def run() -> None:
    app = AudioFutbolApp()
    raise SystemExit(app.run())
