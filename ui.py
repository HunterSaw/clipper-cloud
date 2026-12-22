from html import escape
import streamlit as st


def style():
    st.markdown('''<style>
    @import url('https://fonts.googleapis.com/css2?family=Manrope:wght@400;500;600;700;800&display=swap');
    :root{--lime:#b6f56b;--panel:#161a20;--muted:#9ba5b5}
    .stApp{background:#0e1116;color:#edf0f5;font-family:Manrope, sans-serif}
    header[data-testid="stHeader"]{background:transparent}
    #MainMenu,.stDeployButton,[data-testid="stDecoration"]{display:none}
    @media(max-width:800px){
      .stApp input,.stApp textarea{font-size:16px!important}
      .stApp button,[data-testid="stSelectbox"] [data-baseweb="select"]>div{min-height:44px}
      .stApp .block-container{padding-top:4.2rem;padding-bottom:calc(4rem + env(safe-area-inset-bottom))}
      .stApp .brand{margin-bottom:0}
      .stApp [data-testid="stForm"]{padding:14px}
    }
    .block-container{max-width:1240px;padding-top:2.2rem;padding-bottom:4rem}
    [data-testid="stSidebar"]{background:#12161c;border-right:1px solid #272d35}
    h1,h2,h3,h4{font-family:Manrope,sans-serif!important;letter-spacing:-.04em}
    .brand{display:flex;align-items:center;gap:12px;font-weight:800;font-size:25px;letter-spacing:-1px;margin-bottom:24px}
    .brand .mark{display:grid;place-items:center;width:38px;height:38px;background:var(--lime);color:#18220d;border-radius:12px;font-size:22px}
    .brand .badge{margin-left:auto;letter-spacing:1.7px;font:10px monospace;color:var(--muted);border:1px solid #343b46;border-radius:24px;padding:7px 11px}
    .eyebrow{font-size:11px;letter-spacing:2.6px;color:var(--lime);font-weight:800;text-transform:uppercase;margin-bottom:18px}
    .hero{position:relative;overflow:hidden;border:1px solid #323b33;background:radial-gradient(ellipse at 100% 0%,#293827 0,transparent 60%),#171c20;border-radius:24px;padding:38px;margin:12px 0 28px}
    .hero h1{max-width:75%;font-size:clamp(32px,4vw,52px);line-height:1.13;margin:0;font-weight:800;padding:0}
    .hero h1 span{color:var(--lime)}
    .hero p{color:#adb5c1;font-size:14px;max-width:65%;margin:18px 0 0;line-height:1.8}
    .hero .visual{position:absolute;right:5%;top:15%;height:70%;width:100px;border-radius:16px;background:#b6f56b;transform:rotate(9deg);box-shadow:12px 8px 0 #536748,24px 16px 0 #303d2f;display:grid;place-items:center;color:#233115;font-size:32px}
    .visual small{position:absolute;bottom:12px;font:11px monospace}
    .welcome{padding:26px 30px;border-radius:20px;background:#171d18;border:1px solid #34402e;margin:10px 0 26px}
    .welcome h2{font-size:30px;padding:0;margin:0}.welcome p{color:#a7b29f;margin:8px 0 0;font-size:14px}
    .feature{display:flex;gap:16px;padding:18px 0;border-top:1px solid #2b3038;align-items:flex-start}
    .feature .num{font:12px monospace;color:var(--lime);margin-top:3px}.feature strong{font-size:14px}.feature p{font-size:12px;color:var(--muted);margin:6px 0 0}
    [data-testid="stMetric"]{padding:18px 20px;border:1px solid #2b333d;background:#161b22;border-radius:16px}
    [data-testid="stMetricValue"]{font-family:Manrope,sans-serif;font-size:29px;font-weight:800}
    [data-testid="stMetricLabel"]{color:#a6b0be;font-size:12px}
    [data-testid="stForm"]{background:#161b22;border:1px solid #303844;padding:24px;border-radius:18px}
    [data-testid="stVerticalBlockBorderWrapper"]{border-radius:18px}
    .stApp button{border-radius:10px;min-height:42px;font-weight:600}
    .stApp button[kind="primary"],.stApp button[kind="primaryFormSubmit"]{background:var(--lime)!important;border:0;color:#18210f!important}
    .stApp button[kind="primary"]:hover{background:#d0ff9b!important}
    .stApp a{color:var(--lime)}
    [data-testid="stProgress"] [role="progressbar"]>div>div{background:var(--lime)}
    [data-testid="stTabs"] button{padding:10px 14px}
    .footer{border-top:1px solid #2b3038;padding-top:20px;color:#83909f;font-size:11px;display:flex;justify-content:space-between;margin-top:32px}
    @media(max-width:700px){.hero{padding:25px}.hero h1{max-width:100%}.hero p{max-width:100%}.hero .visual{display:none}.brand .badge{font-size:8px}.block-container{padding-inline:18px}.welcome{padding:20px}.footer{display:block}}
    </style>''', unsafe_allow_html=True)


def brand():
    st.markdown('<div class="brand"><span class="mark">✂</span> clipper<span class="badge">CREATOR WORKSPACE</span></div>', unsafe_allow_html=True)


def hero():
    st.markdown('''<div class="hero"><div class="eyebrow">Меньше монтажа. Больше контента.</div>
    <h1>Длинная запись.<br><span>Короткий путь в рекомендации.</span></h1>
    <p>Превратите видео и стримы в вертикальные клипы. Яркие моменты, чистый звук и субтитры с подсветкой — в одной студии.</p>
    <div class="visual">▶<small>9 : 16</small></div></div>''', unsafe_allow_html=True)


def welcome(name):
    st.markdown(f'<div class="welcome"><div class="eyebrow">Ваша студия готова</div><h2>Создавайте, {escape(name)}.</h2><p>Загрузите запись. Найдите момент. Опубликуйте клип.</p></div>', unsafe_allow_html=True)


def features():
    for n, title, text in [("01", "Любимый источник", "Файл, YouTube или публичная запись Twitch."), ("02", "Моменты без повторов", "Автоматический выбор непересекающихся фрагментов."), ("03", "Ваш стиль", "Формат, качество и субтитры под вашу площадку.")]:
        st.markdown(f'<div class="feature"><span class="num">{n}</span><div><strong>{title}</strong><p>{text}</p></div></div>', unsafe_allow_html=True)
