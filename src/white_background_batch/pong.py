import math
import random
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSettings, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPaintEvent, QPen, QPixmap, QMouseEvent
from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout, QWidget

WIDTH = 640
HEIGHT = 400
LOGO_HEIGHT = 130
LOGO_OPACITY = 0.5
PADDLE_WIDTH = 10
PADDLE_HEIGHT = 80
PADDLE_MARGIN = 20
BALL_SIZE = 12
START_SPEED = 5.0
MAX_SPEED = 15.0
AI_SPEED = 4.2
SERVE_FRAMES = 60
FRAME_MS = 16
PLAYER_COLOR = QColor("#c8102e")
AI_COLOR = QColor("#ededed")
BACKGROUND_COLOR = QColor("#101010")
MIDLINE_COLOR = QColor("#383838")


def _settings() -> QSettings:
    return QSettings("MPR", "MPR Remove BG")


class _PongCanvas(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(WIDTH, HEIGHT)
        self.setMouseTracking(True)
        
        # Find logo with fallback paths (works in both dev and PyInstaller builds)
        logo_path = Path(__file__).parent / "assets" / "mpr_logo.png"
        if not logo_path.exists():
            logo_path = Path(sys.executable).parent / "_internal" / "assets" / "mpr_logo.png"
        if not logo_path.exists():
            logo_path = Path(sys.executable).parent / "assets" / "mpr_logo.png"
        
        self.logo = QPixmap(str(logo_path))
        
        settings = _settings()
        self.player_score = settings.value("pong/player_score", 0, type=int)
        self.ai_score = settings.value("pong/ai_score", 0, type=int)
        self.player_center = HEIGHT / 2
        self.ai_center = HEIGHT / 2
        self.ball = QPointF(WIDTH / 2, HEIGHT / 2)
        self.velocity = QPointF(0, 0)
        self.serve_frames = SERVE_FRAMES
        self._serve(toward_player=random.random() < 0.5)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._step)
        self.timer.start(FRAME_MS)

    def _serve(self, toward_player: bool) -> None:
        self.ball = QPointF(WIDTH / 2, HEIGHT / 2)
        angle = random.uniform(-0.4, 0.4)
        direction = -1 if toward_player else 1
        self.velocity = QPointF(direction * START_SPEED * math.cos(angle), START_SPEED * math.sin(angle))
        self.serve_frames = SERVE_FRAMES

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        half = PADDLE_HEIGHT / 2
        self.player_center = min(max(event.position().y(), half), HEIGHT - half)

    def _step(self) -> None:
        if self.serve_frames > 0:
            self.serve_frames -= 1
            self.update()
            return

        self.ball += self.velocity
        radius = BALL_SIZE / 2
        if self.ball.y() < radius:
            self.ball.setY(radius)
            self.velocity.setY(abs(self.velocity.y()))
        elif self.ball.y() > HEIGHT - radius:
            self.ball.setY(HEIGHT - radius)
            self.velocity.setY(-abs(self.velocity.y()))

        half = PADDLE_HEIGHT / 2
        delta = self.ball.y() - self.ai_center
        self.ai_center += min(max(delta, -AI_SPEED), AI_SPEED)
        self.ai_center = min(max(self.ai_center, half), HEIGHT - half)

        ball_rect = QRectF(self.ball.x() - radius, self.ball.y() - radius, BALL_SIZE, BALL_SIZE)
        player_rect = QRectF(PADDLE_MARGIN, self.player_center - half, PADDLE_WIDTH, PADDLE_HEIGHT)
        ai_rect = QRectF(WIDTH - PADDLE_MARGIN - PADDLE_WIDTH, self.ai_center - half, PADDLE_WIDTH, PADDLE_HEIGHT)

        if self.velocity.x() < 0 and ball_rect.intersects(player_rect):
            self._bounce(player_rect.right() + radius, self.player_center, going_right=True)
        elif self.velocity.x() > 0 and ball_rect.intersects(ai_rect):
            self._bounce(ai_rect.left() - radius, self.ai_center, going_right=False)

        if self.ball.x() < 0:
            self.ai_score += 1
            self._serve(toward_player=True)
            self._save_scores()
        elif self.ball.x() > WIDTH:
            self.player_score += 1
            self._serve(toward_player=False)
            self._save_scores()

        self.update()

    def _save_scores(self) -> None:
        settings = _settings()
        settings.setValue("pong/player_score", self.player_score)
        settings.setValue("pong/ai_score", self.ai_score)

    def reset_scores(self) -> None:
        self.player_score = 0
        self.ai_score = 0
        self._save_scores()
        self.update()

    def _bounce(self, x: float, paddle_center: float, going_right: bool) -> None:
        offset = (self.ball.y() - paddle_center) / (PADDLE_HEIGHT / 2)
        speed = min(math.hypot(self.velocity.x(), self.velocity.y()) * 1.05, MAX_SPEED)
        sign = 1 if going_right else -1
        self.velocity = QPointF(sign * speed * math.cos(offset * 0.9), speed * math.sin(offset * 0.9))
        self.ball.setX(x)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), BACKGROUND_COLOR)

        if not self.logo.isNull():
            logo = self.logo.scaledToHeight(LOGO_HEIGHT, Qt.TransformationMode.SmoothTransformation)
            painter.setOpacity(LOGO_OPACITY)
            painter.drawPixmap((WIDTH - logo.width()) // 2, (HEIGHT - logo.height()) // 2, logo)
            painter.setOpacity(1.0)

        painter.setPen(QPen(MIDLINE_COLOR, 2, Qt.PenStyle.DashLine))
        painter.drawLine(WIDTH // 2, 0, WIDTH // 2, HEIGHT)

        painter.setPen(Qt.PenStyle.NoPen)
        half = PADDLE_HEIGHT / 2
        painter.setBrush(PLAYER_COLOR)
        painter.drawRect(QRectF(PADDLE_MARGIN, self.player_center - half, PADDLE_WIDTH, PADDLE_HEIGHT))
        painter.setBrush(AI_COLOR)
        painter.drawRect(QRectF(WIDTH - PADDLE_MARGIN - PADDLE_WIDTH, self.ai_center - half, PADDLE_WIDTH, PADDLE_HEIGHT))
        painter.drawEllipse(QRectF(self.ball.x() - BALL_SIZE / 2, self.ball.y() - BALL_SIZE / 2, BALL_SIZE, BALL_SIZE))

        painter.setPen(AI_COLOR)
        font = QFont()
        font.setPointSize(20)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QRectF(0, 8, WIDTH / 2 - 20, 40), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(self.player_score))
        painter.drawText(QRectF(WIDTH / 2 + 20, 8, WIDTH / 2 - 20, 40), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, str(self.ai_score))

        speed = math.hypot(self.velocity.x(), self.velocity.y())
        bar = QRectF(WIDTH / 2 - 80, HEIGHT - 22, 160, 6)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(MIDLINE_COLOR)
        painter.drawRoundedRect(bar, 3, 3)
        painter.setBrush(PLAYER_COLOR)
        painter.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * min(speed / MAX_SPEED, 1.0), bar.height()), 3, 3)
        small_font = QFont()
        small_font.setPointSize(9)
        painter.setFont(small_font)
        painter.setPen(AI_COLOR)
        painter.drawText(QRectF(0, HEIGHT - 44, WIDTH, 18), Qt.AlignmentFlag.AlignCenter, f"Balsnelheid: {speed:.1f} / {MAX_SPEED:.0f}")
        painter.end()


class PongDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Pong")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        self.canvas = _PongCanvas()
        layout.addWidget(self.canvas)
        hint = QLabel("Beweeg de muis om je rode paddle te bewegen. Esc sluit het spel.")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(hint)
        reset_button = QPushButton("Score resetten")
        reset_button.clicked.connect(self.canvas.reset_scores)
        layout.addWidget(reset_button, alignment=Qt.AlignmentFlag.AlignCenter)

    def done(self, result: int) -> None:
        self.canvas.timer.stop()
        super().done(result)
