"""
credentials_dialog.py - Telas de Configuração e Validação de Credenciais LG ThinQ

Projetado com princípios do Impeccable:
- Tipografia inspirada no Notion (família Inter, ritmo vertical, proporções confortáveis e hierarquia clara).
- Suporte nativo completo aos 3 temas do app: Dark Glass, True Black e Light Mode.
- Resolução automática do tema do sistema operacional Windows por padrão.
- Alternância de visibilidade do token PAT (Mostrar/Ocultar com ícones SVG).
- Atalho direto para o portal oficial LG ThinQ Developer (Connect).
- Teste de conexão animado (loading_success.py): o botão vira um spinner, desliza até o centro,
  abre em verde com check (ou em vermelho com X) e só então mostra a mensagem do resultado.
- A chamada à API da LG fica no ThinQClient (validate_credentials); o diálogo só cuida da interface.
- Integração transparente e segura com Windows DPAPI.
"""

import sys
import os
from typing import Optional
from PySide6 import QtCore, QtGui, QtWidgets

import credentials_backend
from common import FONT_STACK, init_app_fonts, svg_to_pixmap
from loading_success import LoadingSuccessButton, MotionClock, Spring, clamp
from theme import resolve_theme_palette
from thinq_client import ThinQClient

# Tempo mínimo do spinner, para o resultado não "piscar" quando a LG responde rápido
MIN_LOADING_SECONDS = 0.9

# ---------------------------------------------------------------------
# Ícones Minimalistas Vetoriais (SVG puros)
# ---------------------------------------------------------------------
SVG_KEY = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 2l-2 2m-7.61 7.61a5.5 5.5 0 1 1-7.778 7.778 5.5 5.5 0 0 1 7.777-7.777zm0 0L15.5 7.5m0 0l3 3L22 7l-3-3m-3.5 3.5L19 4"/></svg>"""

SVG_SHIELD = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>"""

SVG_CLOSE = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>"""

SVG_EYE = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>"""

SVG_EYE_OFF = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"/><line x1="1" y1="1" x2="23" y2="23"/></svg>"""

SVG_AC = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="4" width="20" height="12" rx="2"/><line x1="6" y1="12" x2="18" y2="12"/><line x1="6" y1="18" x2="6" y2="20"/><line x1="12" y1="18" x2="12" y2="20"/><line x1="18" y1="18" x2="18" y2="20"/></svg>"""

# ---------------------------------------------------------------------
# Diálogo Principal de Credenciais
# ---------------------------------------------------------------------
class CredentialsDialog(QtWidgets.QDialog):
    credentials_saved = QtCore.Signal(dict)

    def __init__(self, parent=None, theme_mode: Optional[str] = None, client: Optional[ThinQClient] = None):
        super().__init__(parent)
        init_app_fonts()

        self.setWindowTitle("Configuração LG ThinQ")
        self.setFixedSize(550, 640)
        self.setWindowFlags(QtCore.Qt.WindowType.FramelessWindowHint | QtCore.Qt.WindowType.Dialog)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)

        base_dir = os.path.dirname(os.path.abspath(__file__))
        app_ico_path = os.path.join(base_dir, "assets", "app_icon.ico")
        if os.path.exists(app_ico_path):
            self.setWindowIcon(QtGui.QIcon(app_ico_path))

        default_font = QtGui.QFont("Inter", 10)
        default_font.setStyleHint(QtGui.QFont.StyleHint.SansSerif)
        self.setFont(default_font)

        self._resolved_theme, self.palette = resolve_theme_palette(theme_mode)
        self._devices_found = []
        self._drag_pos = None
        self._pat_visible = False

        # Rede: reaproveita o cliente do painel; sem ele (primeira execução), usa um próprio
        self._owns_client = client is None
        self._client = client if client is not None else ThinQClient(parent=self)
        self._client.validation_finished.connect(self._on_validation_finished)
        self._pending_request: Optional[int] = None
        self._result: Optional[tuple] = None

        # Fades do formulário e da mensagem: --spring-fade (420 32) do tokens.css
        self._form_fade = Spring(1, 420, 32)
        self._msg_fade = Spring(0, 420, 32)
        self._fade_clock = MotionClock(self._fade_frame, self._fade_render, self)
        self._fade_clock.idle_check = lambda: self._form_fade.settled() and self._msg_fade.settled()

        self._setup_ui()
        self._apply_theme()
        self._load_initial_values()

    def _setup_ui(self):
        root_layout = QtWidgets.QVBoxLayout(self)
        root_layout.setContentsMargins(14, 14, 14, 14)

        # Container Principal
        self.container = QtWidgets.QFrame(self)
        self.container.setObjectName("CredsContainer")

        # Sombra suave com profundidade
        shadow = QtWidgets.QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(32)
        shadow.setOffset(0, 10)
        shadow.setColor(QtGui.QColor(0, 0, 0, 120 if not self.palette["is_light"] else 50))
        self.container.setGraphicsEffect(shadow)
        root_layout.addWidget(self.container)

        container_layout = QtWidgets.QVBoxLayout(self.container)
        container_layout.setContentsMargins(28, 26, 28, 28)
        container_layout.setSpacing(18)

        # 1. Header (Ícone Badge + Título + Fechar)
        header_row = QtWidgets.QHBoxLayout()
        header_row.setSpacing(16)

        self.icon_badge = QtWidgets.QLabel()
        self.icon_badge.setFixedSize(42, 42)
        self.icon_badge.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        header_row.addWidget(self.icon_badge)

        title_box = QtWidgets.QVBoxLayout()
        title_box.setSpacing(4)
        self.lbl_title = QtWidgets.QLabel("Conectar LG ThinQ")
        self.lbl_subtitle = QtWidgets.QLabel("Controle direto do seu ar-condicionado pelo Windows")
        
        title_box.addWidget(self.lbl_title)
        title_box.addWidget(self.lbl_subtitle)
        header_row.addLayout(title_box)

        header_row.addStretch()

        self.btn_close = QtWidgets.QPushButton()
        self.btn_close.setFixedSize(32, 32)
        self.btn_close.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.btn_close.clicked.connect(self.reject)
        header_row.addWidget(self.btn_close)

        container_layout.addLayout(header_row)

        # Linha divisória sutil
        self.sep = QtWidgets.QFrame()
        self.sep.setFixedHeight(1)
        container_layout.addWidget(self.sep)

        # 2. Stacked Widget: Página 0 (Formulário) | Página 1 (Status / Validação)
        self.stack = QtWidgets.QStackedWidget()
        self.stack.setStyleSheet("background: transparent; border: none;")
        container_layout.addWidget(self.stack)

        # ---- Página 0: Formulário de Credenciais ----
        page_form = QtWidgets.QWidget()
        form_layout = QtWidgets.QVBoxLayout(page_form)
        form_layout.setContentsMargins(0, 4, 0, 0)
        form_layout.setSpacing(16)

        # PAT: Header da label + Badge
        pat_header = QtWidgets.QHBoxLayout()
        pat_header.setSpacing(8)
        self.lbl_pat = QtWidgets.QLabel("Personal Access Token (PAT)")
        pat_header.addWidget(self.lbl_pat)

        self.badge_required = QtWidgets.QLabel("Obrigatório")
        pat_header.addWidget(self.badge_required)
        pat_header.addStretch()

        self.btn_pat_portal = QtWidgets.QPushButton("Obter Token ↗")
        self.btn_pat_portal.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.btn_pat_portal.clicked.connect(self._open_thinq_portal)
        pat_header.addWidget(self.btn_pat_portal)

        form_layout.addLayout(pat_header)

        # Input PAT com botão de visibilidade embutido
        pat_box = QtWidgets.QHBoxLayout()
        pat_box.setSpacing(8)

        self.input_pat = QtWidgets.QLineEdit()
        self.input_pat.setPlaceholderText("Cole o token PAT gerado no portal ThinQ...")
        self.input_pat.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.input_pat.setFixedHeight(42)
        self.input_pat.returnPressed.connect(self._start_validation)
        pat_box.addWidget(self.input_pat)

        self.btn_toggle_pat = QtWidgets.QPushButton()
        self.btn_toggle_pat.setFixedSize(42, 42)
        self.btn_toggle_pat.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_pat.setToolTip("Mostrar/Ocultar Token")
        self.btn_toggle_pat.clicked.connect(self._toggle_pat_visibility)
        pat_box.addWidget(self.btn_toggle_pat)

        form_layout.addLayout(pat_box)

        # Linha dupla: País + Client ID
        row_fields = QtWidgets.QHBoxLayout()
        row_fields.setSpacing(14)

        # Coluna País
        col_country = QtWidgets.QVBoxLayout()
        col_country.setSpacing(6)
        self.lbl_country = QtWidgets.QLabel("País da Conta")
        col_country.addWidget(self.lbl_country)

        self.input_country = QtWidgets.QLineEdit()
        self.input_country.setText("BR")
        self.input_country.setMaxLength(3)
        self.input_country.setFixedHeight(42)
        self.input_country.returnPressed.connect(self._start_validation)
        col_country.addWidget(self.input_country)

        self.lbl_country_help = QtWidgets.QLabel("Código de 2 ou 3 letras (ex: BR, US, PT)")
        col_country.addWidget(self.lbl_country_help)
        row_fields.addLayout(col_country, 1)

        # Coluna Client ID
        col_client = QtWidgets.QVBoxLayout()
        col_client.setSpacing(6)
        self.lbl_client = QtWidgets.QLabel("Client ID")
        col_client.addWidget(self.lbl_client)

        self.input_client_id = QtWidgets.QLineEdit()
        self.input_client_id.setText("windows_ac_tray_app")
        self.input_client_id.setFixedHeight(42)
        self.input_client_id.returnPressed.connect(self._start_validation)
        col_client.addWidget(self.input_client_id)

        self.lbl_client_help = QtWidgets.QLabel("Identificador do aplicativo no ThinQ")
        col_client.addWidget(self.lbl_client_help)
        row_fields.addLayout(col_client, 2)

        form_layout.addLayout(row_fields)

        # Card informativo sobre segurança e privacidade
        self.privacy_card = QtWidgets.QFrame()
        self.privacy_card.setObjectName("PrivacyCard")
        priv_layout = QtWidgets.QHBoxLayout(self.privacy_card)
        priv_layout.setContentsMargins(16, 14, 16, 14)
        priv_layout.setSpacing(14)

        self.shield_icon = QtWidgets.QLabel()
        self.shield_icon.setFixedSize(26, 26)
        priv_layout.addWidget(self.shield_icon)

        priv_text_box = QtWidgets.QVBoxLayout()
        priv_text_box.setSpacing(3)
        self.lbl_priv_title = QtWidgets.QLabel("Criptografia Local (Windows DPAPI)")
        self.lbl_priv_desc = QtWidgets.QLabel("Suas credenciais são protegidas com a chave da sua conta do Windows e salvas exclusivamente nesta máquina. Nenhuma informação é enviada a terceiros.")
        self.lbl_priv_desc.setWordWrap(True)
        priv_text_box.addWidget(self.lbl_priv_title)
        priv_text_box.addWidget(self.lbl_priv_desc)
        priv_layout.addLayout(priv_text_box)
        form_layout.addWidget(self.privacy_card)

        form_layout.addStretch()

        # Botões de Ação Inferiores (Cancelar + Testar e Salvar)
        btn_box = QtWidgets.QHBoxLayout()
        btn_box.setSpacing(12)

        self.btn_cancel = QtWidgets.QPushButton("Cancelar")
        self.btn_cancel.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.setFixedHeight(44)
        self.btn_cancel.clicked.connect(self.reject)
        btn_box.addWidget(self.btn_cancel, 1)

        self.btn_validate = QtWidgets.QPushButton("Testar Conexão e Salvar")
        self.btn_validate.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.btn_validate.setFixedHeight(44)
        self.btn_validate.clicked.connect(self._start_validation)
        btn_box.addWidget(self.btn_validate, 2)

        form_layout.addLayout(btn_box)
        self.stack.addWidget(page_form)
        self.page_form = page_form
        self._form_opacity = QtWidgets.QGraphicsOpacityEffect(page_form)
        self._form_opacity.setOpacity(1.0)
        self._form_opacity.setEnabled(False)
        page_form.setGraphicsEffect(self._form_opacity)

        # O botão real some (sem mexer no layout) enquanto a versão animada está na tela
        sp = self.btn_validate.sizePolicy()
        sp.setRetainSizeWhenHidden(True)
        self.btn_validate.setSizePolicy(sp)

        # ---- Página 1: Status de Validação (Carregando / Sucesso / Erro) ----
        self.page_status = QtWidgets.QWidget()
        page_status_layout = QtWidgets.QVBoxLayout(self.page_status)
        page_status_layout.setContentsMargins(0, 0, 0, 0)
        page_status_layout.setSpacing(0)

        # Lugar onde a pílula animada (verde/vermelha) fica depois de sair do centro
        self.pill_slot = QtWidgets.QWidget()
        self.pill_slot.setFixedHeight(LoadingSuccessButton.HEIGHT)
        page_status_layout.addSpacing(28)
        page_status_layout.addWidget(self.pill_slot)

        # Mensagem do resultado: aparece com fade + leve subida depois da animação do botão
        self.status_body = QtWidgets.QWidget()
        self._msg_opacity = QtWidgets.QGraphicsOpacityEffect(self.status_body)
        self._msg_opacity.setOpacity(0.0)
        self.status_body.setGraphicsEffect(self._msg_opacity)
        page_status_layout.addWidget(self.status_body, 1)

        self.status_layout = QtWidgets.QVBoxLayout(self.status_body)
        self.status_layout.setContentsMargins(12, 22, 12, 12)
        self.status_layout.setSpacing(18)

        self.lbl_status_title = QtWidgets.QLabel("Conexão Estabelecida!")
        self.lbl_status_title.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.status_layout.addWidget(self.lbl_status_title)

        self.lbl_status_desc = QtWidgets.QLabel("")
        self.lbl_status_desc.setWordWrap(True)
        self.lbl_status_desc.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.status_layout.addWidget(self.lbl_status_desc)

        # Cartão de Aparelho Detectado
        self.device_card = QtWidgets.QFrame()
        self.device_card.setObjectName("DeviceCard")
        dev_layout = QtWidgets.QHBoxLayout(self.device_card)
        dev_layout.setContentsMargins(16, 14, 16, 14)
        dev_layout.setSpacing(14)

        self.ac_badge_icon = QtWidgets.QLabel()
        self.ac_badge_icon.setFixedSize(32, 32)
        dev_layout.addWidget(self.ac_badge_icon)

        dev_text_box = QtWidgets.QVBoxLayout()
        dev_text_box.setSpacing(3)
        self.lbl_device_alias = QtWidgets.QLabel("Ar Condicionado LG")
        self.lbl_device_model = QtWidgets.QLabel("Dual Inverter Voice")
        dev_text_box.addWidget(self.lbl_device_alias)
        dev_text_box.addWidget(self.lbl_device_model)
        dev_layout.addLayout(dev_text_box)
        dev_layout.addStretch()

        self.lbl_device_pill = QtWidgets.QLabel("Pronto")
        dev_layout.addWidget(self.lbl_device_pill)

        self.device_card.hide()
        self.status_layout.addWidget(self.device_card)

        # Seletor de dispositivo (se achar múltiplos aparelhos)
        self.device_combo = QtWidgets.QComboBox()
        self.device_combo.setFixedHeight(44)
        self.device_combo.hide()
        self.status_layout.addWidget(self.device_combo)

        self.status_layout.addStretch()

        # Botão de Ação do Status
        self.btn_status_action = QtWidgets.QPushButton("Continuar")
        self.btn_status_action.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.btn_status_action.setFixedHeight(44)
        self.btn_status_action.hide()
        self.btn_status_action.clicked.connect(self._on_status_action_clicked)
        self.status_layout.addWidget(self.btn_status_action)

        self.stack.addWidget(self.page_status)

        # Botão animado por cima de tudo (desenha a si mesmo; não recebe cliques)
        self.morph_button = LoadingSuccessButton(self.container, self.palette, self.btn_validate.text())
        self.morph_button.travel_arrived.connect(self._on_morph_arrived)
        self.morph_button.result_shown.connect(self._on_morph_result_shown)
        self.morph_button.returned.connect(self._on_morph_returned)

    def _apply_theme(self):
        """Aplica os estilos com tipografia no padrão Notion (Inter) e paleta ativa."""
        p = self.palette
        is_light = p["is_light"]

        # Container Principal
        self.container.setStyleSheet(f"""
            QFrame#CredsContainer {{
                background-color: {p["bg_color"]};
                border: 1px solid {p["panel_border"]};
                border-radius: 22px;
            }}
        """)

        # Header Badge
        badge_bg = "rgba(56, 189, 248, 0.12)" if not is_light else "rgba(2, 132, 199, 0.10)"
        self.icon_badge.setStyleSheet(f"background-color: {badge_bg}; border-radius: 12px;")
        self.icon_badge.setPixmap(svg_to_pixmap(SVG_KEY, 24, 24, p["accent_primary"]))

        # Textos do Header (Notion-grade scale)
        self.lbl_title.setStyleSheet(f"""
            color: {p['text_primary']};
            font-size: 20px;
            font-weight: 700;
            font-family: {FONT_STACK};
            letter-spacing: -0.02em;
            border: none;
        """)
        self.lbl_subtitle.setStyleSheet(f"""
            color: {p['text_secondary']};
            font-size: 13.5px;
            font-weight: 400;
            font-family: {FONT_STACK};
            border: none;
        """)

        # Botão Fechar
        self.btn_close.setIcon(QtGui.QIcon(svg_to_pixmap(SVG_CLOSE, 16, 16, p["text_secondary"])))
        self.btn_close.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                border: none;
                border-radius: 16px;
            }}
            QPushButton:hover {{
                background-color: {p["card_hover"]};
            }}
        """)

        # Separador
        self.sep.setStyleSheet(f"background-color: {p['border_color']}; border: none;")

        # Labels e Badges do Form
        self.lbl_pat.setStyleSheet(f"""
            color: {p['text_primary']};
            font-size: 13.5px;
            font-weight: 600;
            font-family: {FONT_STACK};
        """)
        self.badge_required.setStyleSheet(f"""
            color: {p['accent_primary']};
            background-color: {badge_bg};
            border: 1px solid {p['border_color']};
            font-size: 11px;
            font-weight: 600;
            font-family: {FONT_STACK};
            padding: 3px 8px;
            border-radius: 6px;
        """)

        self.btn_pat_portal.setStyleSheet(f"""
            QPushButton {{
                color: {p['accent_primary']};
                background: transparent;
                border: none;
                font-size: 12.5px;
                font-weight: 600;
                font-family: {FONT_STACK};
            }}
            QPushButton:hover {{
                text-decoration: underline;
                color: {p['accent_hover']};
            }}
        """)

        # Inputs Style (Notion-grade height & padding)
        input_css = f"""
            QLineEdit {{
                background-color: {p["input_bg"]};
                color: {p["text_primary"]};
                border: 1.2px solid {p["input_border"]};
                border-radius: 10px;
                padding: 10px 14px;
                font-size: 14px;
                font-family: {FONT_STACK};
                selection-background-color: {p["accent_primary"]};
                selection-color: {p["accent_primary_text"]};
            }}
            QLineEdit:focus {{
                border: 1.8px solid {p["input_border_focus"]};
            }}
            QLineEdit:hover:!focus {{
                border: 1.2px solid {p["card_active"]};
            }}
        """
        self.input_pat.setStyleSheet(input_css)
        self.input_country.setStyleSheet(input_css)
        self.input_client_id.setStyleSheet(input_css)

        # Botão de alternar visibilidade do PAT
        self._update_eye_icon()
        self.btn_toggle_pat.setStyleSheet(f"""
            QPushButton {{
                background-color: {p["card_bg"]};
                border: 1.2px solid {p["input_border"]};
                border-radius: 10px;
            }}
            QPushButton:hover {{
                background-color: {p["card_hover"]};
            }}
        """)

        # Labels de ajuda (legíveis, 12px+)
        self.lbl_country.setStyleSheet(f"""
            color: {p['text_primary']};
            font-size: 13.5px;
            font-weight: 600;
            font-family: {FONT_STACK};
        """)
        self.lbl_country_help.setStyleSheet(f"""
            color: {p['text_muted']};
            font-size: 12px;
            font-family: {FONT_STACK};
        """)
        self.lbl_client.setStyleSheet(f"""
            color: {p['text_primary']};
            font-size: 13.5px;
            font-weight: 600;
            font-family: {FONT_STACK};
        """)
        self.lbl_client_help.setStyleSheet(f"""
            color: {p['text_muted']};
            font-size: 12px;
            font-family: {FONT_STACK};
        """)

        # Card de Privacidade
        self.privacy_card.setStyleSheet(f"""
            QFrame#PrivacyCard {{
                background-color: {p["card_bg"]};
                border: 1px solid {p["border_color"]};
                border-radius: 14px;
            }}
        """)
        self.shield_icon.setPixmap(svg_to_pixmap(SVG_SHIELD, 24, 24, p["accent_green"]))
        self.lbl_priv_title.setStyleSheet(f"""
            color: {p['text_primary']};
            font-size: 13.5px;
            font-weight: 600;
            font-family: {FONT_STACK};
            border: none;
        """)
        self.lbl_priv_desc.setStyleSheet(f"""
            color: {p['text_secondary']};
            font-size: 12.5px;
            line-height: 1.45;
            font-family: {FONT_STACK};
            border: none;
        """)

        # Botão Cancelar
        self.btn_cancel.setStyleSheet(f"""
            QPushButton {{
                background-color: {p["btn_sec_bg"]};
                color: {p["btn_sec_text"]};
                font-size: 14px;
                font-weight: 600;
                font-family: {FONT_STACK};
                border-radius: 10px;
                border: 1px solid {p["border_color"]};
            }}
            QPushButton:hover {{
                background-color: {p["btn_sec_hover"]};
            }}
        """)

        # Botão Validar / Salvar (Primário)
        self.btn_validate.setStyleSheet(f"""
            QPushButton {{
                background-color: {p["accent_primary"]};
                color: {p["accent_primary_text"]};
                font-size: 14px;
                font-weight: 600;
                font-family: {FONT_STACK};
                letter-spacing: -0.01em;
                border-radius: 10px;
                border: none;
            }}
            QPushButton:hover {{
                background-color: {p["accent_hover"]};
            }}
            QPushButton:disabled {{
                background-color: {p["card_active"]};
                color: {p["text_muted"]};
            }}
        """)

        # Estilos da Página de Status
        self.lbl_status_title.setStyleSheet(f"""
            color: {p['text_primary']};
            font-size: 20px;
            font-weight: 700;
            font-family: {FONT_STACK};
            letter-spacing: -0.02em;
        """)
        self.lbl_status_desc.setStyleSheet(f"""
            color: {p['text_secondary']};
            font-size: 14px;
            line-height: 1.5;
            font-family: {FONT_STACK};
        """)

        self.device_card.setStyleSheet(f"""
            QFrame#DeviceCard {{
                background-color: {p["card_bg"]};
                border: 1px solid {p["border_color"]};
                border-radius: 14px;
            }}
        """)
        self.ac_badge_icon.setPixmap(svg_to_pixmap(SVG_AC, 26, 26, p["accent_primary"]))
        self.lbl_device_alias.setStyleSheet(f"""
            color: {p['text_primary']};
            font-size: 15px;
            font-weight: 700;
            font-family: {FONT_STACK};
            border: none;
        """)
        self.lbl_device_model.setStyleSheet(f"""
            color: {p['text_secondary']};
            font-size: 13px;
            font-family: {FONT_STACK};
            border: none;
        """)
        self.lbl_device_pill.setStyleSheet(f"""
            color: {p['accent_green']};
            background-color: rgba(74, 222, 128, 0.15);
            border: 1px solid rgba(74, 222, 128, 0.35);
            font-size: 12px;
            font-weight: 600;
            font-family: {FONT_STACK};
            padding: 4px 10px;
            border-radius: 10px;
        """)

        self.device_combo.setStyleSheet(f"""
            QComboBox {{
                background-color: {p["input_bg"]};
                color: {p["text_primary"]};
                border: 1.2px solid {p["input_border"]};
                border-radius: 10px;
                padding: 10px 14px;
                font-size: 13.5px;
                font-family: {FONT_STACK};
            }}
            QComboBox::drop-down {{
                border: none;
            }}
            QComboBox QAbstractItemView {{
                background-color: {p["bg_color"]};
                color: {p["text_primary"]};
                selection-background-color: {p["accent_primary"]};
                selection-color: {p["accent_primary_text"]};
                border: 1px solid {p["border_color"]};
            }}
        """)

        self.btn_status_action.setStyleSheet(self.btn_validate.styleSheet())
        if hasattr(self, "morph_button"):
            self.morph_button.set_palette(p)

    def _update_eye_icon(self):
        svg = SVG_EYE if self._pat_visible else SVG_EYE_OFF
        self.btn_toggle_pat.setIcon(QtGui.QIcon(svg_to_pixmap(svg, 20, 20, self.palette["text_secondary"])))

    def _toggle_pat_visibility(self):
        self._pat_visible = not self._pat_visible
        mode = QtWidgets.QLineEdit.EchoMode.Normal if self._pat_visible else QtWidgets.QLineEdit.EchoMode.Password
        self.input_pat.setEchoMode(mode)
        self._update_eye_icon()

    def _open_thinq_portal(self):
        QtGui.QDesktopServices.openUrl(QtCore.QUrl("https://connect-pat.lgthinq.com/login"))

    def _load_initial_values(self):
        creds = credentials_backend.load_credentials()
        if creds:
            self.input_pat.setText(creds.get("pat", ""))
            self.input_country.setText(creds.get("country", "BR"))
            self.input_client_id.setText(creds.get("client_id", "windows_ac_tray_app"))

    # ------------------------------------------------------------------
    # Fluxo do teste de conexão
    # ------------------------------------------------------------------
    def _set_form_enabled(self, enabled: bool):
        for w in (self.input_pat, self.input_country, self.input_client_id, self.btn_toggle_pat,
                  self.btn_pat_portal, self.btn_cancel, self.btn_validate):
            w.setEnabled(enabled)

    def _start_validation(self):
        if self._pending_request is not None or self.morph_button.state != "idle":
            return
        pat = self.input_pat.text().strip()
        country = self.input_country.text().strip().upper()
        client_id = self.input_client_id.text().strip()

        if not pat:
            self.input_pat.setStyleSheet(self.input_pat.styleSheet() + f"; border: 1.8px solid {self.palette['accent_red']};")
            self.input_pat.setFocus()
            return

        # 1. Carregando: o botão fecha num círculo com spinner no próprio lugar
        rect = QtCore.QRect(self.btn_validate.mapTo(self.container, QtCore.QPoint(0, 0)), self.btn_validate.size())
        self._set_form_enabled(False)
        self.btn_validate.hide()
        self.morph_button.start_loading(rect)

        self._result = None
        self._pending_request = self._client.validate_credentials(pat, country, client_id)

    def _on_validation_finished(self, request_id: int, ok: bool, payload):
        if request_id != self._pending_request:
            return
        self._pending_request = None
        self._result = (ok, payload)
        wait = max(0.0, MIN_LOADING_SECONDS - self.morph_button.loading_elapsed())
        QtCore.QTimer.singleShot(int(wait * 1000), self._reveal_result)

    def _reveal_result(self):
        # 2. O formulário some e o círculo (ainda girando) vai para o meio da tela
        if self._result is None or self.morph_button.state != "loading":
            return
        self._form_fade.t = 0
        self._fade_clock.wake()
        center = QtCore.QPointF(self.container.width() / 2, self.container.height() / 2)
        self.morph_button.travel_to(center)

    def _on_morph_arrived(self):
        # 3. No centro: abre em verde com check ou em vermelho com X
        ok, payload = self._result
        self._fill_status(ok, payload)
        self.stack.setCurrentIndex(1)
        self.morph_button.finish(ok, "Conectado" if ok else "Falhou")

    def _on_morph_result_shown(self):
        # 4. A pílula sobe para o topo e a mensagem aparece embaixo dela
        self.page_status.layout().activate()
        slot = self.pill_slot.mapTo(self.container, self.pill_slot.rect().center())
        self.morph_button.move_to(QtCore.QPointF(slot) + QtCore.QPointF(0.5, 0.5))
        QtCore.QTimer.singleShot(140, self._show_message)

    def _show_message(self):
        self._msg_fade.t = 1
        self._fade_clock.wake()
        self.btn_status_action.setFocus()

    def _fill_status(self, ok: bool, payload):
        if ok:
            devices = payload
            self._devices_found = devices
            self.lbl_status_title.setText("Tudo pronto para controlar seu ar")
            if len(devices) == 1:
                dev = devices[0]
                self.lbl_status_desc.setText("Seu token funcionou e encontramos o aparelho abaixo. "
                                             "Salve para começar a usar o painel.")
                self.lbl_device_alias.setText(dev["alias"])
                self.lbl_device_model.setText(f"Modelo: {dev['model']}")
                self.device_card.show()
                self.device_combo.hide()
            else:
                self.lbl_status_desc.setText(f"Seu token funcionou e encontramos {len(devices)} aparelhos LG na sua conta. "
                                             "Escolha qual o painel vai controlar:")
                self.device_combo.clear()
                for d in devices:
                    self.device_combo.addItem(f"{d['alias']} ({d['model']})", d["deviceId"])
                self.device_combo.show()
                self.device_card.hide()
            self.btn_status_action.setText("Salvar e Abrir Painel")
        else:
            self._devices_found = []
            self.lbl_status_title.setText("Não conseguimos conectar")
            self.lbl_status_desc.setText(str(payload))
            self.device_card.hide()
            self.device_combo.hide()
            self.btn_status_action.setText("Voltar e Corrigir")
        self.btn_status_action.show()

    def _go_back_to_form(self):
        # Caminho inverso: mensagem some, formulário volta e o botão desliza de volta ao lugar
        self._msg_fade.t = 0
        self._fade_clock.wake()

        def back():
            self.stack.setCurrentIndex(0)
            self._form_fade.t = 1
            self._fade_clock.wake()
            self.morph_button.go_back()
        QtCore.QTimer.singleShot(160, back)

    def _on_morph_returned(self):
        self.btn_validate.show()
        self._set_form_enabled(True)
        self.input_pat.setFocus()

    def _fade_frame(self, dt: float):
        self._form_fade.step(dt)
        self._msg_fade.step(dt)

    @staticmethod
    def _set_effect_opacity(effect: QtWidgets.QGraphicsOpacityEffect, value: float):
        # Totalmente opaco: desliga o efeito para o Qt desenhar o widget direto (texto nítido)
        value = clamp(value, 0, 1)
        effect.setOpacity(value)
        effect.setEnabled(value < 0.999)

    def _fade_render(self):
        self._set_effect_opacity(self._form_opacity, self._form_fade.x)
        m = self._msg_fade.x
        self._set_effect_opacity(self._msg_opacity, m)
        self.status_layout.setContentsMargins(12, 22 + round((1 - clamp(m, 0, 1.2)) * 12), 12, 12)

    def _on_status_action_clicked(self):
        if self._msg_fade.t < 1:
            return
        if self._devices_found:
            selected_device_id = self._devices_found[0]["deviceId"]
            if self.device_combo.isVisible() and self.device_combo.count() > 0:
                selected_device_id = self.device_combo.currentData()

            pat = self.input_pat.text().strip()
            country = self.input_country.text().strip().upper()
            client_id = self.input_client_id.text().strip()

            credentials_backend.save_credentials(
                pat=pat,
                country=country,
                client_id=client_id,
                device_id=selected_device_id
            )

            self.credentials_saved.emit({
                "pat": pat,
                "country": country,
                "client_id": client_id,
                "device_id": selected_device_id
            })
            self.accept()
        else:
            self._go_back_to_form()

    def done(self, result: int):
        self._pending_request = None
        self.morph_button.stop()
        self._fade_clock.stop()
        try:
            self._client.validation_finished.disconnect(self._on_validation_finished)
        except (RuntimeError, TypeError):
            pass
        if self._owns_client:
            self._client.close()
        super().done(result)

    # Atalhos de Teclado
    def keyPressEvent(self, event: QtGui.QKeyEvent):
        if event.key() == QtCore.Qt.Key.Key_Escape:
            self.reject()
        else:
            super().keyPressEvent(event)

    # Permitir arrastar a janela sem borda
    def mousePressEvent(self, event: QtGui.QMouseEvent):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event: QtGui.QMouseEvent):
        if self._drag_pos is not None and event.buttons() == QtCore.Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent):
        self._drag_pos = None


if __name__ == "__main__":
    app = QtWidgets.QApplication(sys.argv)
    dlg = CredentialsDialog()
    dlg.show()
    sys.exit(app.exec())
