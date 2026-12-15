"""Errores de la aplicación con mensajes listos para mostrar al usuario."""

from __future__ import annotations


class AppError(Exception):
    code = "APP_ERROR"
    message = "Ha ocurrido un error inesperado."

    def __init__(self, detail: str = "") -> None:
        self.detail = detail.strip()
        super().__init__(self.user_message)

    @property
    def user_message(self) -> str:
        return f"{self.message} {self.detail}".strip()

    def __str__(self) -> str:
        return self.user_message


class StopRequested(AppError):
    code = "STOPPED"
    message = "Detenido por el usuario."


# ---------------------------------------------------------------- navegador
class BrowserUnavailable(AppError):
    code = "BROWSER_UNAVAILABLE"
    message = "No encuentro Chrome ni Edge para abrir Flow."


class LoginRequired(AppError):
    code = "LOGIN_REQUIRED"
    message = "Inicia sesión en la ventana de Chrome y vuelve a intentarlo."


class FlowServiceError(AppError):
    code = "FLOW_SERVICE"
    message = "El servicio de Flow (flow-mcp) no respondió."


class BotCheck(AppError):
    code = "BOT_CHECK"
    message = "Google ha pedido una verificación. Resuélvela en la ventana de Chrome."


class NoCredits(AppError):
    code = "NO_CREDITS"
    message = "Flow no tiene créditos disponibles hoy. Se puede reanudar mañana sin repetir imágenes."


class PeakHours(AppError):
    code = "PEAK_HOURS"
    message = "Flow está limitando las generaciones ahora mismo. Reintenta más tarde."


class GenerationTimeout(AppError):
    code = "GENERATION_TIMEOUT"
    message = "La generación no ha terminado en el tiempo máximo."


class DownloadTimeout(AppError):
    code = "DOWNLOAD_TIMEOUT"
    message = "No se ha podido descargar el archivo."


# ------------------------------------------------------------------- audio
class TranscriptionError(AppError):
    code = "TRANSCRIPTION_FAILED"
    message = "No se pudo transcribir el audio."


# -------------------------------------------------------------------- plan
class PlanError(AppError):
    code = "PLAN_FAILED"
    message = "No se pudo construir el plan de imágenes."


# --------------------------------------------------------------------- LLM
class LLMError(AppError):
    code = "LLM_FAILED"
    message = "El proveedor de IA no respondió correctamente."


# ------------------------------------------------------------------- media
class MediaFailed(AppError):
    code = "MEDIA_FAILED"
    message = "Falló el procesado de vídeo."


class FfmpegFailed(MediaFailed):
    code = "FFMPEG_FAILED"
    message = "ffmpeg terminó con error."


class MissingImages(MediaFailed):
    code = "MISSING_IMAGES"
    message = "Faltan imágenes para montar el vídeo."
