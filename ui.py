from html import escape
import streamlit as st


def style():
    st.html('''<style>
    @import url('https://fonts.googleapis.com/css2?family=Manrope:wght@300;400;500;600;700;800&display=swap');
    @import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600&display=swap');
    @import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;500;600;700&display=swap');
    
    :root {
        --brand: #b6f56b;
        --brand-dim: #8fd64d;
        --brand-glow: rgba(182, 245, 107, 0.4);
        --brand-soft: rgba(182, 245, 107, 0.12);
        
        --bg: #0a0d11;
        --bg-elevated: #11151c;
        --bg-card: #141922;
        --bg-card-hover: #1a202d;
        --bg-input: #0f131a;
        
        --fg: #f0f4f8;
        --fg-muted: #8b95a3;
        --fg-subtle: #5c6776;
        
        --border: #232a36;
        --border-hover: #303947;
        --border-brand: rgba(182, 245, 107, 0.3);
        
        --shadow-xs: 0 1px 2px rgba(0,0,0,0.3);
        --shadow-sm: 0 2px 8px rgba(0,0,0,0.35);
        --shadow-md: 0 8px 24px rgba(0,0,0,0.4);
        --shadow-lg: 0 16px 48px rgba(0,0,0,0.5);
        --shadow-brand: 0 0 32px rgba(182, 245, 107, 0.15);
        
        --radius-xs: 6px;
        --radius-sm: 10px;
        --radius-md: 14px;
        --radius-lg: 20px;
        --radius-xl: 28px;
        --radius-full: 9999px;
        
        --transition: 150ms cubic-bezier(0.25, 0.46, 0.45, 0.94);
        --transition-slow: 300ms cubic-bezier(0.25, 0.46, 0.45, 0.94);
        --transition-spring: 400ms cubic-bezier(0.34, 1.56, 0.64, 1);
    }
    
    @media (prefers-color-scheme: light) {
        :root {
            --bg: #f8fafc;
            --bg-elevated: #ffffff;
            --bg-card: #ffffff;
            --bg-card-hover: #f1f5f9;
            --bg-input: #f8fafc;
            --fg: #0f172a;
            --fg-muted: #64748b;
            --fg-subtle: #94a3b8;
            --border: #e2e8f0;
            --border-hover: #cbd5e1;
        }
    }
    
    /* Reset & Base */
    .stApp {
        background: var(--bg);
        color: var(--fg);
        font-family: 'Manrope', sans-serif;
        -webkit-font-smoothing: antialiased;
        -moz-osx-font-smoothing: grayscale;
    }
    
    /* Animated gradient background */
    .stApp::before {
        content: '';
        position: fixed;
        inset: 0;
        background: 
            radial-gradient(ellipse 100% 80% at 50% -10%, var(--brand-soft), transparent 60%),
            radial-gradient(ellipse 60% 50% at 100% 100%, rgba(182, 245, 107, 0.03), transparent 50%);
        pointer-events: none;
        z-index: -1;
        animation: bg-shift 20s ease-in-out infinite alternate;
    }
    
    @keyframes bg-shift {
        0% { transform: scale(1) translate(0, 0); }
        100% { transform: scale(1.1) translate(2%, 2%); }
    }
    
    header[data-testid="stHeader"] { background: transparent; }
    #MainMenu, .stDeployButton, [data-testid="stDecoration"] { display: none; }
    
    .block-container {
        max-width: 1400px;
        padding-top: 2.5rem;
        padding-bottom: 5rem;
        padding-inline: 1.5rem;
    }
    
    /* Sidebar - Premium Glassmorphism */
    [data-testid="stSidebar"] {
        background: linear-gradient(180deg, rgba(17, 21, 28, 0.95) 0%, rgba(10, 13, 17, 0.98) 100%);
        backdrop-filter: blur(24px);
        -webkit-backdrop-filter: blur(24px);
        border-right: 1px solid var(--border);
    }
    
    [data-testid="stSidebar"] > div:first-child {
        padding-top: 2rem;
    }
    
    /* Typography */
    h1, h2, h3, h4, h5, h6 {
        font-family: 'Space Grotesk', 'Manrope', sans-serif !important;
        letter-spacing: -0.02em;
        line-height: 1.15;
    }
    
    h1 { font-size: clamp(2.5rem, 5vw, 4rem); font-weight: 700; }
    h2 { font-size: clamp(1.75rem, 3.5vw, 2.5rem); font-weight: 600; }
    h3 { font-size: clamp(1.25rem, 2.5vw, 1.75rem); font-weight: 600; }
    
    /* Brand */
    .brand {
        display: flex;
        align-items: center;
        gap: 14px;
        font-weight: 700;
        font-size: clamp(22px, 2.5vw, 28px);
        letter-spacing: -0.02em;
        margin-bottom: 28px;
        padding: 8px 0;
    }
    
    .brand .mark {
        display: grid;
        place-items: center;
        width: 48px;
        height: 48px;
        background: linear-gradient(135deg, var(--brand) 0%, var(--brand-dim) 100%);
        color: #0f140a;
        border-radius: 16px;
        font-size: 26px;
        box-shadow: var(--shadow-brand), 0 4px 16px rgba(182, 245, 107, 0.25);
        transition: transform var(--transition), box-shadow var(--transition);
        position: relative;
        overflow: hidden;
    }
    
    .brand .mark::after {
        content: '';
        position: absolute;
        inset: -50%;
        background: linear-gradient(90deg, transparent, rgba(255,255,255,0.3), transparent);
        transform: rotate(25deg) translateX(-150%);
        transition: transform 0.6s ease;
    }
    
    .brand:hover .mark {
        transform: scale(1.05) rotate(-3deg);
        box-shadow: var(--shadow-brand), 0 8px 32px rgba(182, 245, 107, 0.35);
    }
    
    .brand:hover .mark::after {
        transform: rotate(25deg) translateX(150%);
    }
    
    .brand .badge {
        margin-left: auto;
        letter-spacing: 1.5px;
        font: 500 11px 'JetBrains Mono', monospace;
        color: var(--fg-muted);
        border: 1px solid var(--border);
        border-radius: var(--radius-full);
        padding: 6px 14px;
        transition: all var(--transition);
    }
    
    .brand:hover .badge {
        color: var(--brand);
        border-color: var(--brand);
        background: var(--brand-soft);
    }
    
    /* Eyebrow / Category label */
    .eyebrow {
        display: inline-flex;
        align-items: center;
        gap: 10px;
        font-size: 11px;
        letter-spacing: 3px;
        color: var(--brand);
        font-weight: 700;
        text-transform: uppercase;
        margin-bottom: 16px;
        font-family: 'JetBrains Mono', monospace;
    }
    
    .eyebrow::before {
        content: '';
        width: 32px;
        height: 2px;
        background: linear-gradient(90deg, var(--brand), transparent);
        border-radius: 2px;
    }
    
    /* Hero Section */
    .hero {
        position: relative;
        overflow: hidden;
        border: 1px solid var(--border);
        background: 
            radial-gradient(ellipse 120% 90% at 100% 0%, rgba(182, 245, 107, 0.08), transparent 50%),
            radial-gradient(ellipse 80% 60% at 0% 100%, rgba(143, 214, 77, 0.05), transparent 50%),
            var(--bg-card);
        border-radius: var(--radius-xl);
        padding: clamp(40px, 6vw, 72px) clamp(40px, 5vw, 64px);
        margin: 16px 0 32px;
        box-shadow: var(--shadow-lg);
    }
    
    .hero::before {
        content: '';
        position: absolute;
        top: 0; left: 0; right: 0;
        height: 1px;
        background: linear-gradient(90deg, transparent, var(--brand), transparent);
        opacity: 0.5;
    }
    
    .hero h1 {
        max-width: 80%;
        font-size: clamp(40px, 6vw, 68px);
        line-height: 1.05;
        margin: 0;
        font-weight: 700;
        background: linear-gradient(135deg, var(--fg) 0%, var(--fg-muted) 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        background-clip: text;
    }
    
    .hero h1 span {
        -webkit-text-fill-color: var(--brand);
        color: var(--brand);
        background: none;
    }
    
    .hero p {
        color: var(--fg-muted);
        font-size: clamp(15px, 1.8vw, 19px);
        max-width: 70%;
        margin: 24px 0 0;
        line-height: 1.7;
        font-weight: 400;
    }
    
    .hero .visual {
        position: absolute;
        right: clamp(3%, 5vw, 8%);
        top: 15%;
        height: 70%;
        width: clamp(100px, 12vw, 150px);
        border-radius: 20px;
        background: linear-gradient(145deg, var(--brand) 0%, var(--brand-dim) 50%, #6abf3d 100%);
        transform: rotate(-8deg);
        box-shadow: 
            10px 8px 0 rgba(83, 103, 72, 0.5),
            20px 16px 0 rgba(48, 61, 47, 0.3),
            0 0 60px rgba(182, 245, 107, 0.3);
        display: grid;
        place-items: center;
        color: #0f140a;
        font-size: clamp(36px, 5vw, 52px);
        animation: float 5s ease-in-out infinite;
        font-family: 'Space Grotesk', sans-serif;
        font-weight: 700;
    }
    
    @keyframes float {
        0%, 100% { transform: rotate(-8deg) translateY(0) scale(1); }
        50% { transform: rotate(-8deg) translateY(-12px) scale(1.02); }
    }
    
    .visual small {
        position: absolute;
        bottom: 16px;
        font: 500 12px 'JetBrains Mono', monospace;
        opacity: 0.85;
        text-transform: uppercase;
        letter-spacing: 2px;
    }
    
    /* Welcome Card */
    .welcome {
        padding: clamp(28px, 4vw, 44px) clamp(32px, 5vw, 52px);
        border-radius: var(--radius-lg);
        background: 
            linear-gradient(135deg, rgba(182, 245, 107, 0.03) 0%, transparent 50%),
            linear-gradient(135deg, var(--bg-elevated) 0%, var(--bg-card) 100%);
        border: 1px solid var(--border);
        margin: 14px 0 30px;
        box-shadow: var(--shadow-md);
        transition: all var(--transition);
        position: relative;
        overflow: hidden;
    }
    
    .welcome::before {
        content: '';
        position: absolute;
        top: 0; left: 0; right: 0;
        height: 2px;
        background: linear-gradient(90deg, transparent, var(--brand), transparent);
        opacity: 0;
        transition: opacity var(--transition);
    }
    
    .welcome:hover {
        border-color: var(--border-hover);
        box-shadow: var(--shadow-lg), var(--shadow-brand);
        transform: translateY(-2px);
    }
    
    .welcome:hover::before {
        opacity: 1;
    }
    
    .welcome h2 {
        font-size: clamp(28px, 4vw, 38px);
        padding: 0;
        margin: 0;
        font-weight: 700;
        background: linear-gradient(135deg, var(--fg) 0%, var(--brand) 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        background-clip: text;
    }
    
    .welcome p {
        color: var(--fg-muted);
        margin: 12px 0 0;
        font-size: clamp(14px, 1.5vw, 16px);
        line-height: 1.65;
    }
    
    /* Feature Cards */
    .features-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
        gap: 16px;
        margin-top: 8px;
    }
    
    .feature {
        padding: 24px;
        border-radius: var(--radius-md);
        background: var(--bg-card);
        border: 1px solid var(--border);
        transition: all var(--transition);
        position: relative;
        overflow: hidden;
    }
    
    .feature::before {
        content: '';
        position: absolute;
        top: 0; left: 0; right: 0;
        height: 2px;
        background: linear-gradient(90deg, var(--brand), var(--brand-dim));
        transform: scaleX(0);
        transform-origin: left;
        transition: transform var(--transition-slow);
    }
    
    .feature:hover {
        border-color: var(--border-hover);
        transform: translateY(-4px);
        box-shadow: var(--shadow-lg);
    }
    
    .feature:hover::before {
        transform: scaleX(1);
    }
    
    .feature .num {
        font: 500 13px 'JetBrains Mono', monospace;
        color: var(--brand);
        margin-bottom: 10px;
        opacity: 0.7;
    }
    
    .feature strong {
        display: block;
        font-size: 16px;
        font-weight: 600;
        margin-bottom: 8px;
    }
    
    .feature p {
        font-size: 13.5px;
        color: var(--fg-muted);
        margin: 0;
        line-height: 1.6;
    }
    
    /* Metrics */
    [data-testid="stMetric"] {
        padding: 24px 28px;
        border: 1px solid var(--border);
        background: linear-gradient(145deg, var(--bg-card) 0%, var(--bg-elevated) 100%);
        border-radius: var(--radius-lg);
        transition: all var(--transition);
        position: relative;
        overflow: hidden;
    }
    
    [data-testid="stMetric"]::before {
        content: '';
        position: absolute;
        top: 0; left: 0; right: 0;
        height: 2px;
        background: linear-gradient(90deg, var(--brand), var(--brand-dim));
        opacity: 0;
        transition: opacity var(--transition);
    }
    
    [data-testid="stMetric"]:hover {
        border-color: var(--border-hover);
        box-shadow: var(--shadow-lg);
        transform: translateY(-3px);
    }
    
    [data-testid="stMetric"]:hover::before {
        opacity: 1;
    }
    
    [data-testid="stMetricValue"] {
        font-family: 'JetBrains Mono', monospace !important;
        font-size: clamp(32px, 4vw, 44px) !important;
        font-weight: 700 !important;
        background: linear-gradient(135deg, var(--fg) 0%, var(--brand) 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        background-clip: text;
    }
    
    [data-testid="stMetricLabel"] {
        color: var(--fg-subtle) !important;
        font-size: 12px !important;
        font-weight: 500;
        letter-spacing: 0.5px;
        text-transform: uppercase;
        font-family: 'JetBrains Mono', monospace !important;
    }
    
    /* Forms - Premium Glassmorphism */
    [data-testid="stForm"] {
        background: 
            linear-gradient(135deg, rgba(182, 245, 107, 0.02) 0%, transparent 50%),
            rgba(17, 21, 28, 0.85);
        backdrop-filter: blur(24px);
        -webkit-backdrop-filter: blur(24px);
        border: 1px solid var(--border);
        padding: clamp(24px, 4vw, 36px);
        border-radius: var(--radius-xl);
        box-shadow: var(--shadow-lg);
    }
    
    [data-testid="stVerticalBlockBorderWrapper"] {
        border-radius: var(--radius-md);
        border-color: var(--border) !important;
        background: var(--bg-input) !important;
    }
    
    /* Inputs */
    .stApp input, .stApp textarea, .stApp [data-baseweb="select"] > div,
    .stApp [data-baseweb="input"] input, .stApp [data-baseweb="textarea"] textarea {
        border-radius: var(--radius-md) !important;
        border: 1px solid var(--border) !important;
        background: var(--bg-input) !important;
        color: var(--fg) !important;
        transition: all var(--transition) !important;
        font-family: 'Manrope', sans-serif !important;
    }
    
    .stApp input:focus, .stApp textarea:focus, 
    .stApp [data-baseweb="select"] > div:focus-within,
    .stApp [data-baseweb="input"] input:focus,
    .stApp [data-baseweb="textarea"] textarea:focus {
        border-color: var(--brand) !important;
        box-shadow: 0 0 0 3px var(--brand-soft) !important;
        background: var(--bg-elevated) !important;
    }
    
    .stApp textarea {
        min-height: 120px;
        resize: vertical;
        font-family: 'JetBrains Mono', monospace !important;
        font-size: 13px !important;
        line-height: 1.7 !important;
    }
    
    .stApp label {
        font-weight: 500 !important;
        color: var(--fg) !important;
        font-size: 13.5px !important;
    }
    
    /* Select dropdown */
    .stApp [data-baseweb="popover"] [data-baseweb="menu"] {
        background: var(--bg-card) !important;
        border: 1px solid var(--border) !important;
        border-radius: var(--radius-md) !important;
        box-shadow: var(--shadow-lg) !important;
    }
    
    .stApp [data-baseweb="menu"] li:hover {
        background: var(--brand-soft) !important;
    }
    
    /* Buttons */
    .stApp button {
        border-radius: var(--radius-md) !important;
        min-height: 48px !important;
        font-weight: 600 !important;
        font-size: 14.5px !important;
        letter-spacing: 0.3px !important;
        transition: all var(--transition) !important;
        position: relative;
        overflow: hidden;
        font-family: 'Manrope', sans-serif !important;
    }
    
    .stApp button::before {
        content: '';
        position: absolute;
        inset: 0;
        background: linear-gradient(135deg, rgba(255,255,255,0.1), transparent);
        opacity: 0;
        transition: opacity var(--transition);
    }
    
    .stApp button:hover::before {
        opacity: 1;
    }
    
    .stApp button:active {
        transform: scale(0.98);
    }
    
    .stApp button[kind="primary"],
    .stApp button[kind="primaryFormSubmit"] {
        background: linear-gradient(135deg, var(--brand) 0%, var(--brand-dim) 100%) !important;
        border: none !important;
        color: #0f140a !important;
        box-shadow: var(--shadow-brand), 0 4px 20px rgba(182, 245, 107, 0.3) !important;
    }
    
    .stApp button[kind="primary"]:hover,
    .stApp button[kind="primaryFormSubmit"]:hover {
        background: linear-gradient(135deg, #d0ff9b 0%, var(--brand) 100%) !important;
        box-shadow: var(--shadow-brand), 0 8px 32px rgba(182, 245, 107, 0.4) !important;
        transform: translateY(-2px) !important;
    }
    
    .stApp button[kind="secondary"] {
        background: var(--bg-card) !important;
        border: 1px solid var(--border) !important;
        color: var(--fg) !important;
    }
    
    .stApp button[kind="secondary"]:hover {
        border-color: var(--border-hover) !important;
        background: var(--bg-card-hover) !important;
        transform: translateY(-2px) !important;
    }
    
    /* Links */
    .stApp a {
        color: var(--brand);
        text-decoration: none;
        transition: color var(--transition);
    }
    
    .stApp a:hover {
        color: #d0ff9b;
        text-decoration: underline;
    }
    
    /* Progress bar */
    [data-testid="stProgress"] {
        border-radius: var(--radius-full) !important;
    }
    
    [data-testid="stProgress"] [role="progressbar"] > div {
        border-radius: var(--radius-full) !important;
        background: var(--bg-input) !important;
    }
    
    [data-testid="stProgress"] [role="progressbar"] > div > div {
        background: linear-gradient(90deg, var(--brand) 0%, var(--brand-dim) 100%) !important;
        border-radius: var(--radius-full);
        box-shadow: var(--shadow-brand);
        transition: width 0.3s cubic-bezier(0.25, 0.46, 0.45, 0.94);
    }
    
    /* Tabs */
    [data-testid="stTabs"] {
        border-bottom: 1px solid var(--border);
        margin-bottom: 1.5rem;
    }
    
    [data-testid="stTabs"] button {
        padding: 14px 24px;
        font-weight: 500;
        font-size: 14px;
        background: transparent;
        border: none;
        border-bottom: 2px solid transparent;
        color: var(--fg-muted);
        transition: all var(--transition);
        margin-right: 8px;
    }
    
    [data-testid="stTabs"] button[aria-selected="true"] {
        color: var(--brand);
        border-bottom-color: var(--brand);
        background: transparent;
    }
    
    [data-testid="stTabs"] button:hover:not([aria-selected="true"]) {
        color: var(--fg);
        background: transparent;
    }
    
    /* Expanders */
    [data-testid="stExpander"] {
        border-radius: var(--radius-md) !important;
        border: 1px solid var(--border) !important;
        background: var(--bg-card) !important;
        box-shadow: var(--shadow-sm) !important;
    }
    
    [data-testid="stExpander"] summary {
        font-weight: 600;
        font-size: 14px;
        padding: 16px 20px;
    }
    
    [data-testid="stExpander"] details[open] summary {
        border-bottom: 1px solid var(--border);
    }
    
    /* Containers with border */
    .stApp [data-testid="stVerticalBlockBorderWrapper"] > div:first-child {
        border-radius: var(--radius-md) var(--radius-md) 0 0;
    }
    
    .stApp [data-testid="stVerticalBlockBorderWrapper"] > div:last-child {
        border-radius: 0 0 var(--radius-md) var(--radius-md);
    }
    
    /* Dataframe / Tables */
    [data-testid="stDataFrame"] {
        border-radius: var(--radius-lg) !important;
        border: 1px solid var(--border) !important;
        overflow: hidden;
    }
    
    [data-testid="stDataFrame"] th {
        background: var(--bg-input) !important;
        color: var(--fg-subtle) !important;
        font-weight: 500 !important;
        font-size: 12px !important;
        text-transform: uppercase;
        letter-spacing: 0.5px;
    }
    
    [data-testid="stDataFrame"] td {
        border-color: var(--border) !important;
    }
    
    /* Download buttons in results */
    .stDownloadButton button {
        width: 100% !important;
        justify-content: center !important;
    }
    
    /* Footer */
    .footer {
        border-top: 1px solid var(--border);
        padding-top: 28px;
        color: var(--fg-subtle);
        font-size: 12px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-top: 48px;
        opacity: 0.6;
        font-family: 'JetBrains Mono', monospace;
    }
    
    /* Scrollbar */
    ::-webkit-scrollbar {
        width: 8px;
        height: 8px;
    }
    
    ::-webkit-scrollbar-track {
        background: transparent;
    }
    
    ::-webkit-scrollbar-thumb {
        background: var(--border);
        border-radius: 4px;
        border: 2px solid transparent;
        background-clip: padding-box;
    }
    
    ::-webkit-scrollbar-thumb:hover {
        background: var(--border-hover);
        background-clip: padding-box;
    }
    
    /* Mobile responsive */
    @media (max-width: 900px) {
        .block-container { padding-inline: 1.25rem; }
    }
    
    @media (max-width: 700px) {
        .hero {
            padding: clamp(32px, 6vw, 48px) clamp(24px, 5vw, 32px);
            border-radius: var(--radius-lg);
        }
        .hero h1 { max-width: 100%; }
        .hero p { max-width: 100%; }
        .hero .visual { display: none; }
        .brand .badge { font-size: 9px; padding: 4px 10px; }
        .welcome { padding: 24px; }
        .footer { flex-direction: column; gap: 12px; text-align: center; }
        [data-testid="stSidebar"] { border-radius: 0; }
    }
    
    @media (max-width: 480px) {
        .brand { font-size: 20px; gap: 10px; }
        .brand .mark { width: 40px; height: 40px; font-size: 22px; border-radius: 12px; }
        .hero { padding: 24px; }
        .hero h1 { font-size: 30px; }
        .feature { padding: 20px; }
        .feature strong { font-size: 15px; }
        .feature p { font-size: 12.5px; }
        [data-testid="stMetric"] { padding: 20px 22px; }
        .stApp button { min-height: 46px !important; font-size: 14px !important; }
        [data-testid="stTabs"] button { padding: 12px 16px; font-size: 13px; }
    }
    
    /* Reduced motion */
    @media (prefers-reduced-motion: reduce) {
        *, *::before, *::after {
            animation-duration: 0.01ms !important;
            animation-iteration-count: 1 !important;
            transition-duration: 0.01ms !important;
        }
        .stApp::before { animation: none; }
        .visual { animation: none; }
    }
    
    /* Focus visible for accessibility */
    .stApp button:focus-visible,
    .stApp a:focus-visible,
    .stApp input:focus-visible,
    .stApp textarea:focus-visible,
    .stApp [data-baseweb="select"] > div:focus-visible,
    [data-testid="stTabs"] button:focus-visible {
        outline: 2px solid var(--brand) !important;
        outline-offset: 2px !important;
    }
    
    /* Clip card styling */
    .clip-card {
        background: var(--bg-card);
        border: 1px solid var(--border);
        border-radius: var(--radius-lg);
        overflow: hidden;
        transition: all var(--transition);
    }
    
    .clip-card:hover {
        border-color: var(--border-hover);
        box-shadow: var(--shadow-lg);
        transform: translateY(-2px);
    }
    
    /* Toast/notification styling */
    .stToast {
        border-radius: var(--radius-md) !important;
        box-shadow: var(--shadow-lg) !important;
    }
    
    /* Checkbox/radio styling */
    .stApp [data-baseweb="checkbox"] > div,
    .stApp [data-baseweb="radio"] > div {
        border-color: var(--border) !important;
    }
    
    .stApp [data-baseweb="checkbox"][data-checked="true"] > div,
    .stApp [data-baseweb="radio"][data-checked="true"] > div {
        border-color: var(--brand) !important;
        background: var(--brand-soft) !important;
    }
    
    /* Slider */
    .stApp [data-baseweb="slider"] [role="slider"] {
        background: var(--brand) !important;
        box-shadow: 0 0 0 4px var(--brand-soft) !important;
    }
    
    .stApp [data-baseweb="slider"] [data-baseweb="slider-track"] {
        background: var(--border) !important;
    }
    
    /* File uploader */
    .stApp [data-testid="stFileUploader"] {
        border: 2px dashed var(--border) !important;
        border-radius: var(--radius-lg) !important;
        background: var(--bg-input) !important;
        transition: all var(--transition) !important;
    }
    
    .stApp [data-testid="stFileUploader"]:hover {
        border-color: var(--brand) !important;
        background: var(--brand-soft) !important;
    }
    
    /* Selectbox arrow */
    .stApp [data-baseweb="select"] [aria-label="open"] {
        color: var(--fg-muted) !important;
    }
    
    /* Spinner */
    .stSpinner > div {
        border-top-color: var(--brand) !important;
    }
    </style>''')


def brand():
    st.html('<div class="brand"><span class="mark">✂</span> clipper<span class="badge">CREATOR WORKSPACE</span></div>')


def hero():
    st.html('''<div class="hero"><div class="eyebrow">Меньше монтажа. Больше контента.</div>
    <h1>Длинная запись.<br><span>Короткий путь в рекомендации.</span></h1>
    <p>Превратите видео и стримы в вертикальные клипы. Яркие моменты, чистый звук и субтитры с подсветкой — в одной студии.</p>
    <div class="visual">▶<small>9 : 16</small></div></div>''')


def welcome(name):
    st.html(f'<div class="welcome"><div class="eyebrow">Ваша студия готова</div><h2>Создавайте, {escape(name)}.</h2><p>Загрузите запись. Найдите момент. Опубликуйте клип.</p></div>')


def features():
    st.html('''
    <div class="features-grid">
        <div class="feature"><span class="num">01</span><div><strong>Любимый источник</strong><p>Видеофайл, запись или публичный клип Twitch — просто перетащите или вставьте ссылку.</p></div></div>
        <div class="feature"><span class="num">02</span><div><strong>Умная нарезка ИИ</strong><p>Опишите, что ищете: «только смешное», «про бизнес», «экшен» — нейросеть найдёт лучшие моменты.</p></div></div>
        <div class="feature"><span class="num">03</span><div><strong>Моменты без повторов</strong><p>Автоматический выбор непересекающихся фрагментов с максимальным охватом контента.</p></div></div>
        <div class="feature"><span class="num">04</span><div><strong>Ваш стиль</strong><p>Формат 9:16/1:1/16:9, качество 720p/1080p, субтитры с подсветкой слов под вашу площадку.</p></div></div>
        <div class="feature"><span class="num">05</span><div><strong>Автокадр 9:16</strong><p>Лицо всегда в фокусе над игрой — идеально для Reels и Shorts без ручной настройки.</p></div></div>
        <div class="feature"><span class="num">06</span><div><strong>Готово в Telegram</strong><p>Клипы приходят прямо в бота с таймкодами, оценкой и причиной выбора ИИ.</p></div></div>
    </div>''')


def clip_card_badge(text, color="brand"):
    colors = {
        "brand": "background: linear-gradient(135deg, var(--brand), var(--brand-dim)); color: #0f140a;",
        "muted": "background: var(--bg-input); color: var(--fg-muted); border: 1px solid var(--border);",
        "success": "background: rgba(34, 197, 94, 0.15); color: #4ade80; border: 1px solid rgba(34, 197, 94, 0.3);",
        "warning": "background: rgba(251, 191, 36, 0.15); color: #fbbf24; border: 1px solid rgba(251, 191, 36, 0.3);",
        "info": "background: rgba(59, 130, 246, 0.15); color: #60a5fa; border: 1px solid rgba(59, 130, 246, 0.3);",
    }
    style = colors.get(color, colors["muted"])
    return f'<span style="{style} padding: 4px 10px; border-radius: var(--radius-full); font: 500 11px \'JetBrains Mono\', monospace; letter-spacing: 0.5px;">{escape(text)}</span>'


def render_clip_card(clip, index, total):
    """Render a premium clip card with video, metadata, and actions."""
    uid = clip["uid"]
    duration = clip.get('duration', clip["end"] - clip["start"])
    rating = clip.get("rating")
    ai_reason = clip.get("ai_reason")
    user_prompt = clip.get("user_prompt")
    camera = clip.get("camera")
    
    # Build badges
    badges = [
        clip_card_badge(f"{duration:.1f}s", "muted"),
        clip_card_badge(clip["ratio"], "info"),
        clip_card_badge(clip["quality"], "info"),
    ]
    if camera:
        badges.append(clip_card_badge("Автокадр", "success"))
    if rating:
        score = rating[0]
        badge_color = "success" if score >= 70 else "warning" if score >= 40 else "muted"
        badges.append(clip_card_badge(f"Оценка {score}/100", badge_color))
    
    badges_html = " ".join(badges)
    
    # AI reason
    ai_html = ""
    if ai_reason:
        ai_html = f'<div style="margin-top: 12px; padding: 12px; background: var(--brand-soft); border-radius: var(--radius-sm); border-left: 3px solid var(--brand);"><span style="font: 500 11px \'JetBrains Mono\', monospace; color: var(--brand);">🤖 ИИ:</span> <span style="color: var(--fg); font-size: 13px;">{escape(ai_reason)}</span></div>'
    
    if user_prompt:
        ai_html += f'<div style="margin-top: 8px; padding: 10px; background: var(--bg-input); border-radius: var(--radius-sm);"><span style="font: 500 11px \'JetBrains Mono\', monospace; color: var(--fg-subtle);">🎯 Промпт:</span> <span style="color: var(--fg-muted); font-size: 12.5px;">{escape(user_prompt)}</span></div>'
    
    # Original timestamp
    a, b = clip["start"], clip["end"]
    lo, hi = clip.get("bounds", (0, b - a))
    a, b = a + lo, a + hi
    timestamp = f"{int(a)//60}:{int(a)%60:02} \u2013 {int(b)//60}:{int(b)%60:02}"
    
    rating_html = ''
    if rating:
        rating_html = f'<div style="margin-top: 12px; padding: 10px; background: var(--bg-input); border-radius: var(--radius-sm); font-size: 13px; color: var(--fg-muted);"><span style="font: 500 11px \'JetBrains Mono\', monospace;">\u2b50 Почему выбран:</span> {escape(rating[1])}</div>'
    
    return f'''
    <div class="clip-card">
        <div style="position: relative; aspect-ratio: 16/9; background: var(--bg-input); overflow: hidden;">
            <!-- Video placeholder - actual video rendered by Streamlit -->
        </div>
        <div style="padding: 20px;">
            <div style="display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin-bottom: 12px;">
                <span style="font: 600 14px \'Manrope\', sans-serif; color: var(--fg);">Клип {index:02} из {total}</span>
                <div style="display: flex; gap: 8px; flex-wrap: wrap;">{badges_html}</div>
            </div>
            {ai_html}
            {rating_html}
            <div style="margin-top: 16px; padding-top: 16px; border-top: 1px solid var(--border); display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;">
                <span style="font: 500 12px \'JetBrains Mono\', monospace; color: var(--fg-subtle);">В оригинале: {timestamp}</span>
            </div>
        </div>
    </div>
    '''


def render_empty_state():
    st.html('''
    <div style="text-align: center; padding: 60px 20px; background: var(--bg-card); border: 1px solid var(--border); border-radius: var(--radius-xl);">
        <div style="font-size: 48px; margin-bottom: 16px;">🎬</div>
        <h3 style="margin: 0 0 8px; font-weight: 600;">Пока нет клипов</h3>
        <p style="color: var(--fg-muted); margin: 0; max-width: 400px; margin-left: auto; margin-right: auto;">Загрузите видео и создайте свой первый клип — это займёт пару минут.</p>
    </div>
    ''')


def render_loading_state(message="Обработка..."):
    st.html(f'''
    <div style="text-align: center; padding: 40px; background: var(--bg-card); border: 1px solid var(--border); border-radius: var(--radius-lg);">
        <div style="width: 40px; height: 40px; border: 3px solid var(--border); border-top-color: var(--brand); border-radius: 50%; animation: spin 1s linear infinite; margin: 0 auto 16px;"></div>
        <p style="color: var(--fg-muted); margin: 0;">{escape(message)}</p>
    </div>
    <style>@keyframes spin {{ to {{ transform: rotate(360deg); }} }}</style>
    ''')


def section_header(title, subtitle=None, action=None):
    """Render a section header with optional subtitle and action button."""
    action_html = f'<div>{action}</div>' if action else ''
    subtitle_html = f'<p style="color: var(--fg-muted); margin: 4px 0 0; font-size: 14px;">{escape(subtitle)}</p>' if subtitle else ''
    st.html(f'''
    <div style="display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; margin-bottom: 24px; flex-wrap: wrap;">
        <div>
            <h2 style="margin: 0; font-weight: 600;">{escape(title)}</h2>
            {subtitle_html}
        </div>
        {action_html}
    </div>
    ''')


def card_container(content_html):
    """Wrap content in a premium card container."""
    st.html(f'''
    <div style="background: var(--bg-card); border: 1px solid var(--border); border-radius: var(--radius-lg); padding: 24px; box-shadow: var(--shadow-sm);">
        {content_html}
    </div>
    ''')
