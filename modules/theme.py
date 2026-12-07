"""Single source of truth for the interface colors.

To change the look of the whole project:
  1. Set ACTIVE below to another preset (or edit a preset's hex values).
  2. Copy the same primary color into .streamlit/config.toml (primaryColor) -
     Streamlit's own widgets (radio buttons, progress bar, links) read it from there.
     A unit test fails if the two files disagree.
The same colors are reused in the HTML e-mails so the product looks consistent.
"""

PRESETS = {
    # Deep teal: calm, academic, good contrast with white text on buttons.
    "teal": {
        "primary": "#0f766e",        # buttons, accents, progress
        "primary_dark": "#115e59",   # hover / strong accents
        "primary_soft": "#e6f4f1",   # soft highlight background (sidebar, e-mail header)
        "page_bg": "#f4f8f7",
        "panel_bg": "#ffffff",
        "text_main": "#1f2d2b",
        "text_muted": "#4d6561",
        "border": "#d3e3df",
        "heading_1": "#0b4f4a",
        "heading_2": "#116059",
        "heading_3": "#1a7068",
    },
    # Navy + indigo: formal university look.
    "indigo": {
        "primary": "#3730a3",
        "primary_dark": "#2e2785",
        "primary_soft": "#ecebfa",
        "page_bg": "#f5f5fb",
        "panel_bg": "#ffffff",
        "text_main": "#1f2340",
        "text_muted": "#555a7a",
        "border": "#d9daee",
        "heading_1": "#25207a",
        "heading_2": "#312b95",
        "heading_3": "#4640b0",
    },
    # Burgundy: classic campus colors.
    "burgundy": {
        "primary": "#9f1239",
        "primary_dark": "#7f0e2d",
        "primary_soft": "#fbebef",
        "page_bg": "#fbf6f7",
        "panel_bg": "#ffffff",
        "text_main": "#2f1f24",
        "text_muted": "#6b5057",
        "border": "#ecd9de",
        "heading_1": "#6e0c28",
        "heading_2": "#8a1032",
        "heading_3": "#a3274a",
    },
}

ACTIVE_NAME = "teal"
ACTIVE = PRESETS[ACTIVE_NAME]


def build_css(palette=None):
    """CSS for the Streamlit app, generated from one palette."""
    p = palette or ACTIVE
    return f"""
    <style>
    :root {{
        color-scheme: light;
        --page-bg: {p['page_bg']};
        --panel-bg: {p['panel_bg']};
        --text-main: {p['text_main']};
        --text-muted: {p['text_muted']};
        --accent: {p['primary']};
        --accent-dark: {p['primary_dark']};
        --accent-soft: {p['primary_soft']};
        --border: {p['border']};
    }}
    .stApp {{ background: var(--page-bg); color: var(--text-main); }}
    [data-testid="stSidebar"] {{ background: var(--accent-soft); }}
    [data-testid="stHeader"] {{ background: var(--page-bg); }}
    h1 {{ font-size: 2.45rem !important; color: {p['heading_1']} !important; }}
    h2 {{ font-size: 2rem !important; color: {p['heading_2']} !important; }}
    h3 {{ font-size: 1.55rem !important; color: {p['heading_3']} !important; }}
    p, li, label, [data-testid="stCaptionContainer"] {{
        color: var(--text-main);
        font-size: 1.08rem;
        line-height: 1.6;
    }}
    [data-testid="stCaptionContainer"] {{ color: var(--text-muted); }}
    [data-testid="stWidgetLabel"] p {{ font-size: 1.08rem; font-weight: 600; }}
    input, textarea, [data-baseweb="select"] {{ font-size: 1.05rem !important; }}
    [data-testid="stButton"] button {{
        min-height: 2.8rem;
        padding: 0.45rem 1rem;
        border-radius: 0.65rem;
        font-size: 1.05rem;
        font-weight: 600;
        border-color: var(--border);
    }}
    [data-testid="stButton"] button:hover {{ border-color: var(--accent); color: var(--accent); }}
    [data-testid="stButton"] button[kind="primary"] {{
        background: var(--accent);
        border-color: var(--accent);
        color: #ffffff;
    }}
    [data-testid="stButton"] button[kind="primary"]:hover {{
        background: var(--accent-dark);
        border-color: var(--accent-dark);
        color: #ffffff;
    }}
    [data-testid="stAlert"] {{ border-radius: 0.7rem; font-size: 1.04rem; }}
    [data-testid="stDataFrame"], [data-testid="stTable"] {{
        background: var(--panel-bg);
        border: 1px solid var(--border);
        border-radius: 0.7rem;
        font-size: 1rem;
    }}
    [data-testid="stExpander"] {{
        background: var(--panel-bg);
        border: 1px solid var(--border);
        border-radius: 0.7rem;
    }}
    [data-testid="stMetric"] {{
        background: var(--panel-bg);
        border: 1px solid var(--border);
        border-left: 4px solid var(--accent);
        border-radius: 0.7rem;
        padding: 0.7rem 1rem;
    }}
    [data-baseweb="tab-highlight"] {{ background-color: var(--accent) !important; }}
    hr {{ border-color: var(--border); }}
    </style>
    """
