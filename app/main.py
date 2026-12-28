import streamlit as st
import plotly.graph_objects as go
import pandas as pd
from datetime import date as _date
from processor import cargar_ventas, cargar_compras, resumen_mensual, ranking_pareto
from processor_rrhh import (cargar_rrhh, resumen_mensual_rrhh, ranking_empleados, resumen_por_centro_costo,
                            diagnostico_rrhh, GRUPOS_DETALLE, LABELS_COLS, COLS_SUBTOTAL, COLS_NUMERICAS_DETALLE)
from github_loader import (
    EN_RAILWAY, carpetas_railway, subir_archivo, limpiar_cache,
    obtener_archivo_flujos, leer_config_flujos, guardar_config_flujos,
    cache_disponible, df_cache_get, df_cache_set,
)
from processor_flujos import cargar_por_cobrar, cargar_deudas, TRAMOS, TRAMOS_LABEL

st.set_page_config(
    page_title="Control de Gestión",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Usuarios y roles ──────────────────────────────────────────────────
USERS = {
    "admin":    {"clave": "modopack2026", "rol": "admin"},
    "gerencia": {"clave": "modopack2026", "rol": "gerencia"},
}

# ── Login ───────────────────────────────────────────────────────────────
if "autenticado" not in st.session_state:
    st.session_state.autenticado = False
if "rol" not in st.session_state:
    st.session_state.rol = "admin"

if not st.session_state.autenticado:
    import base64, os

    logo_path = os.path.join(os.path.dirname(__file__), "logo.png")
    if os.path.exists(logo_path):
        with open(logo_path, "rb") as f:
            logo_b64 = base64.b64encode(f.read()).decode()
        logo_src = f"data:image/png;base64,{logo_b64}"
    else:
        logo_src = ""

    st.markdown(f"""
    <style>
    /* Ocultar chrome de Streamlit */
    [data-testid="stHeader"], [data-testid="stToolbar"],
    [data-testid="stDecoration"], #MainMenu {{ display:none !important; }}
    [data-testid="stStatusWidget"] {{ display: none !important; }}

    /* Suprimir gris de rerun */
    [data-stale="true"] {{ opacity: 1 !important; transition: none !important; }}

    /* Fondo blanco total */
    html, body, [data-testid="stAppViewContainer"],
    [data-testid="stApp"], [data-testid="stMain"] {{
        background: #ffffff !important;
    }}
    section[data-testid="stMain"] > div:first-child {{
        padding-top: 0 !important;
    }}

    /* Título fijo arriba-izquierda */
    .titulo-header {{
        position: fixed;
        top: 18px; left: 28px;
        font-size: 13px;
        font-weight: 700;
        letter-spacing: 2.5px;
        text-transform: uppercase;
        color: #1a6b8a;
        z-index: 9999;
    }}

    /* Centrado vertical del contenido */
    .login-center {{
        display: flex;
        flex-direction: column;
        align-items: center;
        padding-top: 6vh;
    }}

    /* Inputs más grandes y mobile-friendly */
    input[type="text"], input[type="password"] {{
        font-size: 17px !important;
        padding: 12px 16px !important;
        height: auto !important;
    }}
    label, [data-testid="stFormLabel"] p {{
        font-size: 15px !important;
        font-weight: 600 !important;
        color: #1a3a4a !important;
    }}
    [data-testid="stFormSubmitButton"] button {{
        font-size: 17px !important;
        font-weight: 700 !important;
        background: #1a6b8a !important;
        color: white !important;
        border-radius: 8px !important;
        padding: 14px !important;
        margin-top: 8px;
    }}
    </style>

    <div class="titulo-header">Control de Gestión</div>

    <div class="login-center">
        <img src="{logo_src}"
             style="width:min(340px,80vw); margin-bottom:32px;">
        <p style="font-size:22px;font-weight:700;color:#1a3a4a;
                  margin-bottom:24px;letter-spacing:0.5px;">
            Bienvenido
        </p>
    </div>
    """, unsafe_allow_html=True)

    _, col, _ = st.columns([1, 2, 1])
    with col:
        with st.form("login"):
            usuario = st.text_input("Usuario", placeholder="Ingrese su usuario")
            clave   = st.text_input("Contraseña", type="password", placeholder="Ingrese su contraseña")
            ok      = st.form_submit_button("Ingresar →", use_container_width=True)
        if ok:
            u = USERS.get(usuario)
            if u and clave == u["clave"]:
                st.session_state.autenticado = True
                st.session_state.rol = u["rol"]
                st.rerun()
            else:
                st.error("Usuario o contraseña incorrectos")

        st.markdown("<div style='margin-top:12px'></div>", unsafe_allow_html=True)
        if st.button("📊 Entrar como Gerencia", use_container_width=True):
            st.session_state.autenticado = True
            st.session_state.rol = "gerencia"
            st.rerun()

    st.markdown("""
    <p style="text-align:center;color:#aab0bb;font-size:12px;margin-top:32px;">
        © 2026 Modopack · Soluciones en Aislación Térmica
    </p>""", unsafe_allow_html=True)
    st.stop()

rol = st.session_state.rol

# ── Config Flujos ──────────────────────────────────────────────────────
if "flujos_config" not in st.session_state:
    st.session_state.flujos_config = (leer_config_flujos() if EN_RAILWAY
                                      else {"gerencia_puede_ver": False})

st.markdown("""
<style>
[data-testid="stMetric"] { background:#f0f2f6; border-radius:8px; padding:12px; }
.stTabs [data-baseweb="tab"] p { font-size: 40px !important; }
.stRadio label p { font-size: 40px !important; }
[data-testid="stStatusWidget"] { display: none !important; }
/* Suprimir gris de rerun */
[data-stale="true"] { opacity: 1 !important; transition: none !important; }
</style>
""", unsafe_allow_html=True)

MESES = ["Ene","Feb","Mar","Abr","May","Jun","Jul","Ago","Sep","Oct","Nov","Dic"]
COLORES = ["#1f77b4","#ff7f0e","#2ca02c","#d62728","#9467bd"]


# ── Carga inicial de carpetas (fuera del sidebar para evitar errores de contexto) ──
# Se usa try/except para que un fallo de red no deje el app en loop infinito.
if EN_RAILWAY and "carpetas_railway" not in st.session_state:
    _keys_carpetas = ["ventas_2025", "ventas_2026", "compras_2025",
                      "compras_2026", "rrhh_2025", "rrhh_2026"]
    if not cache_disponible():
        with st.spinner("📡 Conectando con GitHub y descargando datos..."):
            try:
                st.session_state.carpetas_railway = carpetas_railway()
            except Exception:
                st.session_state.carpetas_railway = {k: "" for k in _keys_carpetas}
    else:
        try:
            st.session_state.carpetas_railway = carpetas_railway()
        except Exception:
            st.session_state.carpetas_railway = {k: "" for k in _keys_carpetas}

if EN_RAILWAY:
    _c = st.session_state.carpetas_railway
    carpeta_ventas_2025  = _c["ventas_2025"]
    carpeta_ventas_2026  = _c["ventas_2026"]
    carpeta_compras_2025 = _c["compras_2025"]
    carpeta_compras_2026 = _c["compras_2026"]
    carpeta_rrhh_2025    = _c["rrhh_2025"]
    carpeta_rrhh_2026    = _c["rrhh_2026"]

# ── Sidebar ───────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("⚙️ Configuración")

    if EN_RAILWAY:
        st.info("📡 Leyendo datos desde GitHub")
    else:
        with st.expander("📁 Carpetas de datos", expanded=False):
            carpeta_ventas_2025 = st.text_input(
                "Carpeta Ventas 2025",
                value=r"C:\Users\pc\OneDrive\Escritorio\2025\VENTAS 2025",
            )
            carpeta_ventas_2026 = st.text_input(
                "Carpeta Ventas 2026",
                value=r"C:\Users\pc\OneDrive\Escritorio\2026\LIBRO VENTAS",
            )
            carpeta_compras_2025 = st.text_input(
                "Carpeta Compras 2025",
                value=r"C:\Users\pc\OneDrive\Escritorio\2025\COMPRAS 2025",
            )
            carpeta_compras_2026 = st.text_input(
                "Carpeta Compras 2026",
                value=r"C:\Users\pc\OneDrive\Escritorio\2026\LIBRO COMPRA",
            )
            carpeta_rrhh_2025 = st.text_input(
                "Carpeta RRHH 2025",
                value=r"C:\Users\pc\OneDrive\Escritorio\2025\REMUNERACIONES 2025",
            )
            carpeta_rrhh_2026 = st.text_input(
                "Carpeta RRHH 2026",
                value=r"C:\Users\pc\OneDrive\Escritorio\2026\LIBRO REMUNERACIONES",
            )

    # Botón deshabilitado mientras se está descargando para evitar loop
    _cargando = EN_RAILWAY and "carpetas_railway" not in st.session_state
    if st.button("🔄 Recargar datos", use_container_width=True, disabled=_cargando):
        if EN_RAILWAY:
            limpiar_cache()
        st.cache_data.clear()
        st.session_state.pop("carpetas_railway", None)
        st.rerun()

    # Uploader — solo admin en Railway
    if EN_RAILWAY and rol == "admin":
        st.divider()
        with st.expander("📤 Subir archivos nuevos", expanded=False):
            archivos = st.file_uploader(
                "Selecciona uno o más archivos SII",
                accept_multiple_files=True,
                type=["csv", "xlsx"],
                key="uploader",
            )
            if st.button("⬆️ Subir a GitHub", use_container_width=True, disabled=not archivos):
                resultados = []
                for f in archivos:
                    ok, msg = subir_archivo(f.name, f.read())
                    resultados.append((ok, msg))
                for ok, msg in resultados:
                    if ok:
                        st.success(msg)
                    else:
                        st.error(msg)
                if any(ok for ok, _ in resultados):
                    limpiar_cache()
                    st.cache_data.clear()
                    st.session_state.pop("carpetas_railway", None)
                    st.rerun()

    # Permisos Gerencia — solo admin
    if rol == "admin":
        st.divider()
        with st.expander("🔐 Permisos Gerencia", expanded=False):
            _cur = st.session_state.flujos_config.get("gerencia_puede_ver", False)
            _nuevo = st.toggle("Gerencia puede ver Flujos", value=_cur, key="toggle_flujos_gerencia")
            if _nuevo != _cur:
                st.session_state.flujos_config["gerencia_puede_ver"] = _nuevo
                if EN_RAILWAY:
                    guardar_config_flujos(st.session_state.flujos_config)
                    st.success("✅ Permiso guardado")

    # Diagnóstico de carga RRHH — solo admin
    if rol == "admin":
        with st.expander("🩺 Diagnóstico carga RRHH", expanded=False):
            if st.button("Ejecutar diagnóstico", use_container_width=True):
                diag = diagnostico_rrhh([carpeta_rrhh_2025, carpeta_rrhh_2026])
                if diag.empty:
                    st.caption("No se encontraron archivos .xlsx de RRHH.")
                else:
                    diag_fmt = diag.copy()
                    diag_fmt["costo_empresa"] = diag_fmt["costo_empresa"].map("${:,.0f}".format)
                    st.dataframe(diag_fmt, use_container_width=True, hide_index=True)

    st.divider()
    umbral = st.slider("Umbral Pareto (%)", 50, 95, 80, 5) / 100


# ── Carga de datos ─────────────────────────────────────────────────────────
@st.cache_data(show_spinner="Cargando flujos...")
def get_flujos():
    if not EN_RAILWAY:
        return pd.DataFrame(), pd.DataFrame()
    cobrar_bytes = obtener_archivo_flujos("POR_COBRAR.xlsx")
    deudas_bytes  = obtener_archivo_flujos("DEUDAS.xlsx")
    df_cobrar = cargar_por_cobrar(cobrar_bytes)[0] if cobrar_bytes else pd.DataFrame()
    df_deudas = cargar_deudas(deudas_bytes)[0]     if deudas_bytes  else pd.DataFrame()
    return df_cobrar, df_deudas

# En Railway: df_cache_get() usa dict a nivel de módulo — persiste entre sesiones del mismo proceso.
# Se recarga solo cuando limpiar_cache() fue llamado (botón "Recargar" o subida de archivo).
# En local: @st.cache_data con los paths como clave (cambian cuando el usuario edita los campos).
if EN_RAILWAY:
    _dfc = df_cache_get()
    if not _dfc:
        with st.spinner("Cargando ventas..."):
            df_cache_set("ventas", cargar_ventas([carpeta_ventas_2025, carpeta_ventas_2026]))
        with st.spinner("Cargando compras..."):
            df_cache_set("compras", cargar_compras([carpeta_compras_2025, carpeta_compras_2026]))
        with st.spinner("Cargando RRHH..."):
            _frames_rrhh = []
            for _c_rrhh in [carpeta_rrhh_2025, carpeta_rrhh_2026]:
                _df_rrhh_tmp = cargar_rrhh(_c_rrhh)
                if not _df_rrhh_tmp.empty:
                    _frames_rrhh.append(_df_rrhh_tmp)
            df_cache_set("rrhh", pd.concat(_frames_rrhh, ignore_index=True) if _frames_rrhh else pd.DataFrame())
        _dfc = df_cache_get()
    df_ventas  = _dfc.get("ventas",  pd.DataFrame())
    df_compras = _dfc.get("compras", pd.DataFrame())
    df_rrhh    = _dfc.get("rrhh",    pd.DataFrame())
else:
    @st.cache_data(show_spinner="Cargando ventas...")
    def _get_ventas_local(c2025, c2026):
        return cargar_ventas([c2025, c2026])

    @st.cache_data(show_spinner="Cargando compras...")
    def _get_compras_local(c2025, c2026):
        return cargar_compras([c2025, c2026])

    @st.cache_data(show_spinner="Cargando RRHH...")
    def _get_rrhh_local(c2025, c2026):
        frames = []
        for c in [c2025, c2026]:
            df = cargar_rrhh(c)
            if not df.empty:
                frames.append(df)
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

    df_ventas  = _get_ventas_local(carpeta_ventas_2025, carpeta_ventas_2026)
    df_compras = _get_compras_local(carpeta_compras_2025, carpeta_compras_2026)
    df_rrhh    = _get_rrhh_local(carpeta_rrhh_2025, carpeta_rrhh_2026)

df_cobrar, df_deudas = get_flujos()

anios_v = sorted(df_ventas["anio"].unique().tolist()) if not df_ventas.empty else []
anios_c = sorted(df_compras["anio"].unique().tolist()) if not df_compras.empty else []
anios_r = sorted(df_rrhh["anio"].unique().tolist()) if not df_rrhh.empty else []
anios_todos = sorted(set(anios_v + anios_c + anios_r))

if not anios_todos:
    st.warning("No se encontraron archivos. Verifica las carpetas en el panel lateral.")
    st.stop()

with st.sidebar:
    anios_disp = [a for a in anios_todos if a >= 2025]
    anios_sel = st.multiselect("Años a comparar", anios_disp, default=anios_disp)

if not anios_sel:
    st.info("Selecciona al menos un año en el panel lateral.")
    st.stop()


# ── Helpers de visualización ──────────────────────────────────────────────────
def grafico_mensual(pivot: pd.DataFrame):
    fig = go.Figure()
    for i, anio in enumerate(sorted(pivot.columns)):
        fig.add_trace(go.Bar(
            name=str(anio),
            x=pivot.index.tolist(),
            y=pivot[anio].tolist(),
            marker_color=COLORES[i % len(COLORES)],
            text=[f"${v:,.0f}" for v in pivot[anio]],
            textposition="outside",
            textfont=dict(size=10),
        ))
    fig.update_layout(
        barmode="group",
        xaxis_title="Mes",
        yaxis_tickformat="$,.0f",
        legend_title="Año",
        height=400,
        margin=dict(t=20, b=20),
    )
    st.plotly_chart(fig, use_container_width=True)


def grafico_barras_h(df_rank, entidad_col, chart_key, valor_col="monto_neto"):
    nombres = df_rank[entidad_col].tolist()[:25]
    montos = df_rank[valor_col].tolist()[:25]
    fig = go.Figure(go.Bar(
        x=montos, y=nombres, orientation="h",
        marker_color="#1f77b4",
        text=[f"${v:,.0f}" for v in montos],
        textposition="outside",
    ))
    fig.update_layout(
        yaxis=dict(autorange="reversed"),
        xaxis_tickformat="$,.0f",
        height=max(250, len(nombres) * 30),
        margin=dict(t=10, b=10, l=10, r=80),
    )
    st.plotly_chart(fig, use_container_width=True)


def grafico_lineas_tendencia(pv_v, pv_c):
    anios = sorted(pv_v.columns.tolist())
    labels, vals_v, vals_c = [], [], []
    for a in anios:
        for m in MESES:
            if m in pv_v.index:
                labels.append(f"{m} '{str(a)[2:]}")
                vals_v.append(float(pv_v.loc[m, a]) if a in pv_v.columns else 0.0)
                vals_c.append(float(pv_c.loc[m, a]) if a in pv_c.columns else 0.0)
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=labels, y=vals_v, name="Ventas",
        mode="lines+markers",
        line=dict(color="#1f77b4", width=2),
        marker=dict(size=5),
    ))
    fig.add_trace(go.Scatter(
        x=labels, y=vals_c, name="Compras",
        mode="lines+markers",
        line=dict(color="#ff7f0e", width=2),
        marker=dict(size=5),
    ))
    fig.update_layout(
        yaxis_tickformat="$,.0f",
        height=350,
        margin=dict(t=20, b=20),
        hovermode="x unified",
        legend=dict(orientation="h", y=1.05, x=1, xanchor="right"),
    )
    st.plotly_chart(fig, use_container_width=True)


def grafico_flujos_tramos(df_cobrar, df_deudas):
    sumas_c = [df_cobrar[t].sum() if not df_cobrar.empty else 0 for t in TRAMOS]
    sumas_d = [df_deudas[t].sum() if not df_deudas.empty else 0 for t in TRAMOS]
    fig = go.Figure()
    fig.add_trace(go.Bar(
        name="Por Cobrar",
        x=TRAMOS_LABEL,
        y=sumas_c,
        marker_color="#1f77b4",
        text=[f"${v:,.0f}" for v in sumas_c],
        textposition="outside",
    ))
    fig.add_trace(go.Bar(
        name="Por Pagar",
        x=TRAMOS_LABEL,
        y=sumas_d,
        marker_color="#ff7f0e",
        text=[f"${v:,.0f}" for v in sumas_d],
        textposition="outside",
    ))
    fig.update_layout(
        barmode="group",
        yaxis_tickformat="$,.0f",
        height=380,
        margin=dict(t=30, b=20),
    )
    st.plotly_chart(fig, use_container_width=True)


def tabla_ranking(df_rank, entidad_col, label):
    t = df_rank[[entidad_col, "rut", "monto_neto", "pct"]].copy()
    t.columns = [label.capitalize(), "RUT", "Monto Neto", "% Total"]
    t["Monto Neto"] = t["Monto Neto"].map("${:,.0f}".format)
    t["% Total"] = t["% Total"].map("{:.1%}".format)
    st.dataframe(t, use_container_width=True, hide_index=True)


def _render_pareto_anio(df, anio, entidad_col, label, umbral, key):
    top, otros, total = ranking_pareto(df, [anio], entidad_col, umbral)
    st.markdown(f"**Top {label}s {anio} — {int(umbral*100)}% del total**")
    grafico_barras_h(top, entidad_col, chart_key=f"{key}_top_{anio}")
    tabla_ranking(top, entidad_col, label)
    monto_otros = otros["monto_neto"].sum()
    pct_otros = monto_otros / total if total > 0 else 0
    with st.expander(f"📦 Otros ({len(otros)} {label}s) — ${monto_otros:,.0f} ({pct_otros:.1%})"):
        if not otros.empty:
            grafico_barras_h(otros, entidad_col, chart_key=f"{key}_otros_{anio}")
            tabla_ranking(otros, entidad_col, label)


def render_pareto(df, anios, entidad_col, label, umbral, key):
    anios_ord = sorted(anios)
    if len(anios_ord) == 1:
        _render_pareto_anio(df, anios_ord[0], entidad_col, label, umbral, key)
    else:
        cols = st.columns(len(anios_ord))
        for col, a in zip(cols, anios_ord):
            with col:
                _render_pareto_anio(df, a, entidad_col, label, umbral, key)


def render_modulo(df, anios, entidad_col, label, umbral, key):
    datos = df[df["anio"].isin(anios)]
    anios_ord = sorted(anios)

    for i, a in enumerate(anios_ord):
        d = datos[datos["anio"] == a]
        prev = datos[datos["anio"] == anios_ord[i-1]] if i > 0 else None
        total_a = d["monto_neto"].sum()
        prev_total = prev["monto_neto"].sum() if prev is not None else None
        delta = f"{((total_a - prev_total) / prev_total * 100):+.1f}%" if prev_total else None
        c1, c2, c3 = st.columns(3)
        c1.metric(f"Total Neto {a}", f"${total_a:,.0f}", delta)
        c2.metric(f"{label.capitalize()}s únicos {a}", d["rut"].nunique())
        c3.metric(f"Docs {a}", len(d))

    st.subheader("Evolución mensual")
    pivot = resumen_mensual(df, anios)
    grafico_mensual(pivot)

    st.divider()
    st.subheader(f"Ranking por {label} — Pareto {int(umbral*100)}/{100-int(umbral*100)}")
    render_pareto(df, anios, entidad_col, label, umbral, key)


def render_resumen(df_v, df_c, df_r, anios, rol="admin"):
    anios = sorted(anios)

    def _pivot_concepto(df, valor_col):
        if df.empty:
            return pd.DataFrame()
        filtrado = df[df["anio"].isin(anios)]
        pivot = (
            filtrado.groupby(["mes", "anio"])[valor_col]
            .sum()
            .reset_index()
            .pivot(index="mes", columns="anio", values=valor_col)
            .fillna(0)
        )
        pivot.index = pivot.index.map(_nombre_mes)
        return pivot

    pv_v = _pivot_concepto(df_v, "monto_neto")
    pv_c = _pivot_concepto(df_c, "monto_neto")
    pv_r = _pivot_concepto(df_r, "costo_empresa") if rol == "admin" else pd.DataFrame()

    all_idx = set(pv_v.index) | set(pv_c.index)
    if not pv_r.empty:
        all_idx |= set(pv_r.index)
    meses_idx = sorted(all_idx, key=lambda m: MESES.index(m) if m in MESES else 99)

    def _alinear(pivot):
        return pivot.reindex(meses_idx).fillna(0) if not pivot.empty else pd.DataFrame(0, index=meses_idx, columns=anios)

    pv_v = _alinear(pv_v)
    pv_c = _alinear(pv_c)
    if rol == "admin":
        pv_r = _alinear(pv_r)

    def _variacion(pivot):
        if len(pivot.columns) < 2:
            return None
        a1, a2 = pivot.columns[-2], pivot.columns[-1]
        var = ((pivot[a2] - pivot[a1]) / pivot[a1].replace(0, float("nan"))) * 100
        return var

    def _tabla_concepto(titulo, pivot, color_neg_es_malo=True):
        st.markdown(f"**{titulo}**")
        tabla = pivot.copy()
        tabla.columns = [str(a) for a in tabla.columns]
        total_row = tabla.sum().rename("TOTAL")
        tabla = pd.concat([tabla, total_row.to_frame().T])

        if len(pivot.columns) >= 2:
            a1, a2 = str(pivot.columns[-2]), str(pivot.columns[-1])
            v1 = tabla[a1].replace(0, float("nan"))
            tabla["Var %"] = ((tabla[a2] - tabla[a1]) / v1 * 100).round(1).map(
                lambda x: f"{x:+.1f}%" if pd.notna(x) else "—"
            )

        def _fmt_num(v):
            try:
                return f"${float(v):,.0f}"
            except Exception:
                return v

        def _color_var(val):
            try:
                n = float(str(val).replace("%", "").replace("+", ""))
                bueno = n >= 0 if color_neg_es_malo else n <= 0
                return "color: #198754" if bueno else "color: #dc3545"
            except Exception:
                return ""

        cols_num = [c for c in tabla.columns if c != "Var %"]
        tabla_fmt = tabla.copy()
        tabla_fmt[cols_num] = tabla_fmt[cols_num].map(_fmt_num)

        styled = tabla_fmt.style.set_properties(**{"text-align": "right"})
        if "Var %" in tabla_fmt.columns:
            styled = styled.map(_color_var, subset=["Var %"])
        styled = styled.set_table_styles([
            {"selector": "th", "props": [("text-align", "center"), ("background-color", "#f0f2f6")]},
            {"selector": "tr:last-child", "props": [("font-weight", "bold"), ("background-color", "#e8eaf6")]},
        ])
        n_filas = len(tabla_fmt)
        st.dataframe(styled, use_container_width=True, height=35 * n_filas + 38)

    # ── Métricas ─────────────────────────────────────────────────────
    def _delta(nuevo, viejo):
        if viejo and viejo != 0:
            return f"{((nuevo - viejo) / abs(viejo)) * 100:+.1f}%"
        return None

    if rol == "admin":
        pv_res = pd.DataFrame(index=meses_idx)
        for a in anios:
            v = pv_v[a] if a in pv_v.columns else 0
            c = pv_c[a] if a in pv_c.columns else 0
            r = pv_r[a] if a in pv_r.columns else 0
            pv_res[a] = v - c - r

        for i, a in enumerate(anios):
            ant = anios[i-1] if i > 0 else None
            tot_v   = pv_v[a].sum()   if a in pv_v.columns   else 0
            tot_c   = pv_c[a].sum()   if a in pv_c.columns   else 0
            tot_r   = pv_r[a].sum()   if a in pv_r.columns   else 0
            tot_res = pv_res[a].sum() if a in pv_res.columns else 0
            v_ant   = pv_v[ant].sum()   if ant and ant in pv_v.columns   else None
            c_ant   = pv_c[ant].sum()   if ant and ant in pv_c.columns   else None
            res_ant = pv_res[ant].sum() if ant and ant in pv_res.columns else None
            c1, c2, c3, c4 = st.columns(4)
            c1.metric(f"Ventas {a}",    f"${tot_v:,.0f}",   _delta(tot_v, v_ant))
            c2.metric(f"Compras {a}",   f"${tot_c:,.0f}",   _delta(tot_c, c_ant))
            c3.metric(f"RRHH {a}",      f"${tot_r:,.0f}")
            c4.metric(f"Resultado {a}", f"${tot_res:,.0f}", _delta(tot_res, res_ant))
    else:
        for i, a in enumerate(anios):
            ant = anios[i-1] if i > 0 else None
            tot_v = pv_v[a].sum() if a in pv_v.columns else 0
            tot_c = pv_c[a].sum() if a in pv_c.columns else 0
            v_ant = pv_v[ant].sum() if ant and ant in pv_v.columns else None
            c_ant = pv_c[ant].sum() if ant and ant in pv_c.columns else None
            c1, c2 = st.columns(2)
            c1.metric(f"Ventas {a}",  f"${tot_v:,.0f}", _delta(tot_v, v_ant))
            c2.metric(f"Compras {a}", f"${tot_c:,.0f}", _delta(tot_c, c_ant))

    st.divider()

    # ── Tablas ───────────────────────────────────────────────────────────────
    if rol == "admin":
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            _tabla_concepto("📈 Ventas", pv_v, color_neg_es_malo=False)
        with col2:
            _tabla_concepto("📉 Compras", pv_c, color_neg_es_malo=True)
        with col3:
            _tabla_concepto("👥 RRHH", pv_r, color_neg_es_malo=True)
        with col4:
            _tabla_concepto("💰 Resultado", pv_res, color_neg_es_malo=False)
    else:
        col1, col2 = st.columns(2)
        with col1:
            _tabla_concepto("📈 Ventas", pv_v, color_neg_es_malo=False)
        with col2:
            _tabla_concepto("📉 Compras", pv_c, color_neg_es_malo=True)

    st.divider()
    st.subheader("Evolución Ventas vs Compras")
    if not pv_v.empty or not pv_c.empty:
        grafico_lineas_tendencia(pv_v, pv_c)


def _nombre_mes(n):
    return MESES[n - 1] if 1 <= n <= 12 else str(n)


def render_rrhh(df, anios, umbral):
    datos = df[df["anio"].isin(anios)]
    anios_ord = sorted(anios)

    for i, a in enumerate(anios_ord):
        d = datos[datos["anio"] == a]
        prev = datos[datos["anio"] == anios_ord[i-1]] if i > 0 else None
        costo_a = d["costo_empresa"].sum()
        prev_costo = prev["costo_empresa"].sum() if prev is not None else None
        delta = f"{((costo_a - prev_costo) / prev_costo * 100):+.1f}%" if prev_costo else None
        liq_a = d["liquido"].sum() if "liquido" in d.columns else 0
        emp_a = d["empleado"].nunique()
        c1, c2, c3 = st.columns(3)
        c1.metric(f"Costo Empresa {a}", f"${costo_a:,.0f}", delta)
        c2.metric(f"Líquido Pagado {a}", f"${liq_a:,.0f}")
        c3.metric(f"Empleados únicos {a}", emp_a)

    st.subheader("Evolución mensual — Costo Empresa")
    pivot = resumen_mensual_rrhh(df, anios)
    grafico_mensual(pivot)

    st.divider()
    st.subheader("Costo por Centro de Costo")
    cc = resumen_por_centro_costo(df, anios)
    fig_cc = go.Figure(go.Bar(
        x=cc["costo_empresa"].tolist(),
        y=cc["centro_costo"].tolist(),
        orientation="h",
        marker_color="#2ca02c",
        text=[f"${v:,.0f}" for v in cc["costo_empresa"]],
        textposition="outside",
    ))
    fig_cc.update_layout(
        yaxis=dict(autorange="reversed"),
        xaxis_tickformat="$,.0f",
        height=max(200, len(cc) * 40),
        margin=dict(t=10, b=10),
    )
    st.plotly_chart(fig_cc, use_container_width=True)

    t = cc[["centro_costo", "costo_empresa", "liquido", "imponible"]].copy()
    t.columns = ["Centro Costo", "Costo Empresa", "Líquido", "Imponible"]
    for col in ["Costo Empresa", "Líquido", "Imponible"]:
        t[col] = t[col].map("${:,.0f}".format)
    st.dataframe(t, use_container_width=True, hide_index=True)

    st.divider()
    st.subheader(f"Ranking Empleados — Pareto {int(umbral*100)}/{100-int(umbral*100)}")
    top, otros, total = ranking_empleados(df, anios, umbral)

    st.markdown(f"**Top empleados — {int(umbral*100)}% del costo**")
    grafico_barras_h(top, "empleado", chart_key="r_top", valor_col="costo_empresa")
    t2 = top[["empleado", "costo_empresa", "pct"]].copy()
    t2.columns = ["Empleado", "Costo Empresa", "% Total"]
    t2["Costo Empresa"] = t2["Costo Empresa"].map("${:,.0f}".format)
    t2["% Total"] = t2["% Total"].map("{:.1%}".format)
    st.dataframe(t2, use_container_width=True, hide_index=True)

    monto_otros = otros["costo_empresa"].sum()
    pct_otros = monto_otros / total if total > 0 else 0
    with st.expander(f"📦 Otros ({len(otros)} empleados) — ${monto_otros:,.0f} ({pct_otros:.1%})"):
        if not otros.empty:
            grafico_barras_h(otros, "empleado", chart_key="r_otros", valor_col="costo_empresa")
            t3 = otros[["empleado", "costo_empresa", "pct"]].copy()
            t3.columns = ["Empleado", "Costo Empresa", "% Total"]
            t3["Costo Empresa"] = t3["Costo Empresa"].map("${:,.0f}".format)
            t3["% Total"] = t3["% Total"].map("{:.1%}".format)
            st.dataframe(t3, use_container_width=True, hide_index=True)


# ── Flujos ───────────────────────────────────────────────────────────────────
def _render_seccion_flujos(df: pd.DataFrame, entidad_col: str, filtro: str = ""):
    if df.empty:
        st.info("No hay datos disponibles. Sube el archivo desde ⚙️ Configuración.")
        return

    if filtro:
        q = filtro.strip().lower()
        mascara = pd.Series(False, index=df.index)
        for col in [entidad_col, "num_factura", "rut", "vendedor"]:
            if col in df.columns:
                mascara |= df[col].astype(str).str.lower().str.contains(q, na=False)
        df = df[mascara]
        if df.empty:
            st.info("Sin resultados para la búsqueda.")
            return

    totales_gen = {t: df[t].sum() for t in TRAMOS}
    total_gen   = sum(totales_gen.values())

    st.metric("**Total general**", f"${total_gen:,.0f}")
    cols = st.columns(5)
    for i, (t, l) in enumerate(zip(TRAMOS, TRAMOS_LABEL)):
        cols[i].metric(l, f"${totales_gen[t]:,.0f}")

    st.divider()

    totales_ent = (
        df.groupby(entidad_col)[TRAMOS]
        .sum()
        .assign(total=lambda x: x[TRAMOS].sum(axis=1))
        .sort_values("total", ascending=False)
    )

    for entidad, row in totales_ent.iterrows():
        total_ent = row["total"]
        st.markdown(
            f"<div style='display:flex;align-items:baseline;gap:0.4em;padding:0.3em 0 0.1em 0'>"
            f"<span style='font-weight:600'>{entidad}</span>"
            f"<span style='font-size:1.2em;font-weight:700'>&nbsp;— ${total_ent:,.0f}</span>"
            f"</div>",
            unsafe_allow_html=True,
        )
        with st.expander("Ver detalle"):
            gcols = st.columns(5)
            for i, (t, l) in enumerate(zip(TRAMOS, TRAMOS_LABEL)):
                gcols[i].metric(l, f"${row[t]:,.0f}")

            grupo = df[df[entidad_col] == entidad].copy()
            disp_cols = [c for c in ["rut", "vendedor", "num_factura", "emision", "vencimiento"] if c in grupo.columns] + TRAMOS
            disp = grupo[disp_cols].copy()
            for t in TRAMOS:
                disp[t] = disp[t].map("${:,.0f}".format)
            disp = disp.rename(columns={
                "rut":         "RUT",
                "vendedor":    "Vendedor",
                "num_factura": "N° Factura",
                "emision":     "Emisión",
                "vencimiento": "Vencimiento",
                "sin_vencer":  "Sin Vencer",
                "d30":         "30 días",
                "d60":         "60 días",
                "d90":         "90 días",
                "mas90":       "Más 90",
            })
            st.dataframe(disp, use_container_width=True, hide_index=True)


def render_flujos(df_cobrar: pd.DataFrame, df_deudas: pd.DataFrame):
    st.markdown(
        """
        <style>
        .stTextInput label p, .stTextInput input,
        .stRadio label p,
        .stExpander summary p, .stExpander details div p,
        .stMarkdown p, .stCaption p,
        .stButton button { font-size: 18px !important; }
        </style>
        """,
        unsafe_allow_html=True,
    )
    c1, c2 = st.columns([8, 2])
    with c2:
        if st.button("🔄 Recargar flujos", key="btn_recargar_flujos"):
            get_flujos.clear()
            limpiar_cache()
            st.rerun()
    with c1:
        st.caption(
            f"Cuentas por Cobrar: {'✅ ' + str(len(df_cobrar)) + ' facturas' if not df_cobrar.empty else '❌ sin datos'} | "
            f"Cuentas por Pagar: {'✅ ' + str(len(df_deudas)) + ' facturas' if not df_deudas.empty else '❌ sin datos'}"
        )

    filtro = st.text_input(
        "🔍 Buscar por cliente, proveedor, N° factura o RUT",
        placeholder="Ej: POLYQUIL, 12345, 76.543.210-1",
        key="flujos_busqueda",
    )

    sub = st.radio(
        "Ver",
        ["💰 Cuentas por Cobrar", "📋 Cuentas por Pagar"],
        horizontal=True,
        label_visibility="collapsed",
    )

    st.divider()

    if sub == "💰 Cuentas por Cobrar":
        _render_seccion_flujos(df_cobrar, "cliente", filtro)
    else:
        _render_seccion_flujos(df_deudas, "proveedor", filtro)


# ── Libro de Remuneraciones ────────────────────────────────────────────────────
def _fmt_pesos(v):
    try:
        f = float(v)
        return f"${f:,.0f}" if f != 0 else "—"
    except Exception:
        return "—"


def _fmt_num_gen(v):
    try:
        f = float(v)
        return f"{f:,.2f}".rstrip("0").rstrip(".") if f != 0 else "—"
    except Exception:
        return "—"


COLS_PESOS = set(COLS_NUMERICAS_DETALLE) - {
    "horas_extras_50", "dias_no_trabajados", "dias_ausencia",
    "dias_licencia", "horas_no_trabajadas", "porcentaje_afp",
}


def _tarjeta_trabajador(row: pd.Series, key_prefix: str):
    for grupo, campos in GRUPOS_DETALLE.items():
        presentes = [c for c in campos if c in row.index]
        if not presentes:
            continue
        no_vacios = [c for c in presentes if row.get(c, 0) not in (0, "", None, "—")]
        if not no_vacios and grupo not in ("👤 Identificación",):
            continue

        subtotal_cols = COLS_SUBTOTAL.get(grupo, [])
        subtotal = sum(float(row.get(c, 0) or 0) for c in subtotal_cols if c in row.index)

        encabezado = grupo
        if subtotal != 0:
            encabezado += f" — **${subtotal:,.0f}**"

        st.markdown(
            f"<div style='font-weight:600;font-size:0.95em;margin-top:0.6em;"
            f"border-left:3px solid #4a90d9;padding-left:0.5em;color:#333'>"
            f"{encabezado}</div>",
            unsafe_allow_html=True,
        )
        cols_mostrar = no_vacios if no_vacios else presentes
        n = min(len(cols_mostrar), 4)
        cols_ui = st.columns(n) if n > 0 else []
        for i, c in enumerate(cols_mostrar):
            val = row.get(c, 0)
            label = LABELS_COLS.get(c, c)
            if c in COLS_PESOS:
                display = _fmt_pesos(val)
            else:
                display = str(val) if val not in (0, "", None) else "—"
            cols_ui[i % n].metric(label, display)

    liq = float(row.get("liquido", 0) or 0)
    costo = float(row.get("costo_empresa", 0) or 0)
    st.markdown(
        f"<div style='display:flex;gap:2em;padding:0.6em 0 0.2em 0;border-top:1px solid #ddd;margin-top:0.4em'>"
        f"<span>💵 <b>Líquido a Pagar:</b> <span style='font-size:1.1em'>${liq:,.0f}</span></span>"
        f"<span>🏢 <b>Costo Empresa:</b> <span style='font-size:1.1em'>${costo:,.0f}</span></span>"
        f"</div>",
        unsafe_allow_html=True,
    )


def render_libro_remuneraciones(df: pd.DataFrame):
    if df.empty:
        st.warning("No hay datos de remuneraciones disponibles.")
        return

    df = df[df["anio"] >= 2026].copy()
    if df.empty:
        st.info("No hay datos de remuneraciones para 2026 en adelante.")
        return

    st.markdown("### 📒 Libro de Remuneraciones")

    subtab_trab, subtab_libro, subtab_buscar = st.tabs([
        "👤 Detalle por Trabajador", "📊 Detalle Libro", "🔍 Buscar Trabajador"
    ])

    orden = st.radio(
        "Orden",
        ["Más reciente primero", "Más antiguo primero"],
        horizontal=True,
        label_visibility="collapsed",
        key="libro_orden",
    )
    ascendente = orden == "Más antiguo primero"

    meses_disponibles = (
        df[["anio", "mes"]]
        .drop_duplicates()
        .sort_values(["anio", "mes"], ascending=ascendente)
        .values.tolist()
    )

    with subtab_trab:
        for anio, mes in meses_disponibles:
            df_mes = df[(df["anio"] == anio) & (df["mes"] == mes)]
            n_emp = len(df_mes)
            costo_total = df_mes["costo_empresa"].sum() if "costo_empresa" in df_mes.columns else 0
            liq_total   = df_mes["liquido"].sum()       if "liquido"       in df_mes.columns else 0
            nombre_mes  = _nombre_mes(mes)

            with st.expander(
                f"**{nombre_mes} {anio}** — {n_emp} trabajadores | "
                f"Costo Empresa: ${costo_total:,.0f} | Líquido: ${liq_total:,.0f}",
                expanded=False,
            ):
                c1, c2, c3 = st.columns(3)
                c1.metric("Trabajadores", n_emp)
                c2.metric("Costo Empresa Total", f"${costo_total:,.0f}")
                c3.metric("Líquido Total", f"${liq_total:,.0f}")
                st.divider()

                for idx, row in df_mes.iterrows():
                    nombre = str(row.get("empleado", "")).strip()
                    liq    = float(row.get("liquido", 0) or 0)
                    costo  = float(row.get("costo_empresa", 0) or 0)
                    st.markdown(
                        f"<div style='padding:0.3em 0 0.1em 0;font-weight:600;font-size:1.05em'>"
                        f"👤 {nombre}"
                        f"<span style='font-weight:400;font-size:0.9em;margin-left:1em;color:#555'>"
                        f"Líquido ${liq:,.0f} · Costo Empresa ${costo:,.0f}</span></div>",
                        unsafe_allow_html=True,
                    )
                    _tarjeta_trabajador(row, key_prefix=f"mes_{anio}_{mes}_{idx}")
                    st.markdown("<hr style='margin:0.4em 0;border-color:#eee'>", unsafe_allow_html=True)

    with subtab_libro:
        ORDEN_COLS_TABLA = [
            "empleado",
            "sueldo_base", "gratificacion", "bonos", "bono_produccion", "bono_comercial",
            "otros_bonos", "aguinaldo", "horas_extras", "comisiones",
            "movilizacion", "colacion", "asig_familiar", "finiquitos",
            "renta_afecta", "renta_imponible", "imponible",
            "desc_salud", "desc_afp", "desc_adicional_isapre", "impuesto_unico",
            "sc_trabajador", "anticipos", "apv", "prestamos_ccaf", "otros_desc_ccaf",
            "prestamos", "prestamos_empresa",
            "sc_empresa", "mutual", "sis", "afp_adicional",
            "costo_empresa", "liquido",
        ]

        cols_tabla = [c for c in ORDEN_COLS_TABLA if c in df.columns]
        labels_tabla = {c: LABELS_COLS.get(c, c) for c in cols_tabla}
        labels_tabla["empleado"] = "Empleado"

        for anio, mes in meses_disponibles:
            df_mes = df[(df["anio"] == anio) & (df["mes"] == mes)].copy()
            n_emp       = len(df_mes)
            costo_total = df_mes["costo_empresa"].sum() if "costo_empresa" in df_mes.columns else 0
            liq_total   = df_mes["liquido"].sum()       if "liquido"       in df_mes.columns else 0
            nombre_mes  = _nombre_mes(mes)

            with st.expander(
                f"**{nombre_mes} {anio}** — {n_emp} trabajadores | "
                f"Costo Empresa: ${costo_total:,.0f} | Líquido: ${liq_total:,.0f}",
                expanded=False,
            ):
                def _fp(v):
                    try:
                        f = float(v)
                        return f"${f:,.0f}" if f != 0 else "—"
                    except Exception:
                        return "—"

                headers = [labels_tabla[c] for c in cols_tabla]
                filas_html = []
                for _, row in df_mes.iterrows():
                    celdas = []
                    for i, c in enumerate(cols_tabla):
                        val = row.get(c, "")
                        txt = str(val).strip() if c == "empleado" else _fp(val)
                        align = "left" if c == "empleado" else "right"
                        sticky = "position:sticky;left:0;background:#fff;z-index:1;white-space:nowrap;" if c == "empleado" else "white-space:nowrap;"
                        celdas.append(f"<td style='padding:4px 10px;{sticky}text-align:{align}'>{txt}</td>")
                    filas_html.append("<tr>" + "".join(celdas) + "</tr>")

                celdas_total = []
                for c in cols_tabla:
                    if c == "empleado":
                        celdas_total.append(
                            "<td style='padding:4px 10px;font-weight:700;background:#e8eaf6;"
                            "position:sticky;left:0;z-index:1;white-space:nowrap;text-align:left'>TOTAL</td>"
                        )
                    else:
                        try:
                            tot = df_mes[c].sum()
                            txt = _fp(tot)
                        except Exception:
                            txt = "—"
                        celdas_total.append(
                            f"<td style='padding:4px 10px;font-weight:700;background:#e8eaf6;"
                            f"white-space:nowrap;text-align:right'>{txt}</td>"
                        )
                filas_html.append("<tr>" + "".join(celdas_total) + "</tr>")

                ths = []
                for c, h in zip(cols_tabla, headers):
                    sticky = ("position:sticky;left:0;z-index:2;background:#f0f2f6;" if c == "empleado"
                              else "background:#f0f2f6;")
                    ths.append(f"<th style='padding:6px 10px;white-space:nowrap;text-align:center;{sticky}'>{h}</th>")

                html = (
                    "<div style='overflow-x:auto;max-height:520px;overflow-y:auto;"
                    "border:1px solid #e0e0e0;border-radius:6px'>"
                    "<table style='border-collapse:collapse;font-size:13px;width:100%'>"
                    "<thead style='position:sticky;top:0;z-index:3'>"
                    "<tr>" + "".join(ths) + "</tr>"
                    "</thead><tbody>"
                    + "".join(filas_html)
                    + "</tbody></table></div>"
                )
                st.markdown(html, unsafe_allow_html=True)

    with subtab_buscar:
        busqueda = st.text_input(
            "Buscar trabajador",
            placeholder="Escribe parte del nombre...",
            key="libro_busqueda",
        )

        if not busqueda.strip():
            st.info("Ingresa parte del nombre del trabajador para ver su historial.")
            return

        q = busqueda.strip().lower()
        df_trab = df[df["empleado"].astype(str).str.lower().str.contains(q, na=False)]

        if df_trab.empty:
            st.warning("No se encontró ningún trabajador con ese nombre.")
            return

        nombres = df_trab["empleado"].unique().tolist()
        if len(nombres) > 1:
            nombre_sel = st.selectbox("Seleccionar trabajador", sorted(nombres), key="libro_sel_trab")
            df_trab = df_trab[df_trab["empleado"] == nombre_sel]
        else:
            nombre_sel = nombres[0]

        st.markdown(f"#### Historial de **{nombre_sel}**")

        df_hist = df_trab.sort_values(["anio", "mes"], ascending=False)

        total_liq   = df_hist["liquido"].sum()       if "liquido"       in df_hist.columns else 0
        total_costo = df_hist["costo_empresa"].sum() if "costo_empresa" in df_hist.columns else 0
        total_imp   = df_hist["impuesto_unico"].sum() if "impuesto_unico" in df_hist.columns else 0

        c1, c2, c3 = st.columns(3)
        c1.metric("Líquido Acumulado", f"${total_liq:,.0f}")
        c2.metric("Costo Empresa Acumulado", f"${total_costo:,.0f}")
        c3.metric("Impuesto Único Acumulado", f"${total_imp:,.0f}")

        st.divider()

        for idx, row in df_hist.iterrows():
            nombre_mes_h = _nombre_mes(int(row["mes"]))
            anio_h       = int(row["anio"])
            liq_h        = float(row.get("liquido", 0) or 0)
            costo_h      = float(row.get("costo_empresa", 0) or 0)

            with st.expander(
                f"**{nombre_mes_h} {anio_h}** — Líquido: ${liq_h:,.0f} | Costo Empresa: ${costo_h:,.0f}",
                expanded=False,
            ):
                _tarjeta_trabajador(row, key_prefix=f"hist_{idx}")


# ── Helpers PDF ───────────────────────────────────────────────────────────────
def _boton_pdf(key, generador_fn, nombre_archivo):
    if st.button("🖨️ Exportar PDF", key=f"btn_pdf_{key}", help="Genera un PDF landscape con el contenido de esta pestaña"):
        with st.spinner("Generando PDF..."):
            try:
                st.session_state[f"pdf_bytes_{key}"] = generador_fn()
            except Exception as e:
                st.error(f"Error al generar PDF: {e}")
    if f"pdf_bytes_{key}" in st.session_state:
        st.download_button(
            "⬇️ Descargar PDF",
            data=st.session_state[f"pdf_bytes_{key}"],
            file_name=nombre_archivo,
            mime="application/pdf",
            key=f"dl_pdf_{key}",
        )


# ── Tabs ──────────────────────────────────────────────────────────────────
_fecha_hoy = _date.today().strftime("%Y%m%d")

_gerencia_ve_flujos = st.session_state.flujos_config.get("gerencia_puede_ver", False)

if rol == "gerencia":
    if _gerencia_ve_flujos:
        tab_res, tab_v, tab_c, tab_f = st.tabs(["📋 Resumen", "📈 Ventas", "📉 Compras", "💸 Flujos"])
    else:
        tab_res, tab_v, tab_c = st.tabs(["📋 Resumen", "📈 Ventas", "📉 Compras"])
        tab_f = None
    tab_r = None
    tab_libro = None
else:
    tab_res, tab_v, tab_c, tab_r, tab_f, tab_libro = st.tabs([
        "📋 Resumen", "📈 Ventas", "📉 Compras", "👥 RRHH", "💸 Flujos", "📒 Libro Remuneraciones"
    ])

with tab_res:
    _boton_pdf(
        "resumen",
        lambda: __import__("pdf_export").generar_pdf_resumen(df_ventas, df_compras, df_rrhh, anios_sel, rol),
        f"resumen_{_fecha_hoy}.pdf",
    )
    st.divider()
    render_resumen(df_ventas, df_compras, df_rrhh, anios_sel, rol)
    if not df_cobrar.empty or not df_deudas.empty:
        st.divider()
        st.subheader("Cartera: Por Cobrar vs Por Pagar por tramo")
        grafico_flujos_tramos(df_cobrar, df_deudas)

with tab_v:
    _boton_pdf(
        "ventas",
        lambda: __import__("pdf_export").generar_pdf_ventas(df_ventas, anios_sel, umbral),
        f"ventas_{_fecha_hoy}.pdf",
    )
    st.divider()
    if df_ventas.empty:
        st.warning("No hay archivos de ventas en la carpeta indicada.")
    else:
        render_modulo(df_ventas, anios_sel, "cliente", "cliente", umbral, "v")

with tab_c:
    _boton_pdf(
        "compras",
        lambda: __import__("pdf_export").generar_pdf_compras(df_compras, anios_sel, umbral),
        f"compras_{_fecha_hoy}.pdf",
    )
    st.divider()
    if df_compras.empty:
        st.warning("No hay archivos de compras en la carpeta indicada.")
    else:
        render_modulo(df_compras, anios_sel, "proveedor", "proveedor", umbral, "c")

if tab_r is not None:
    with tab_r:
        _boton_pdf(
            "rrhh",
            lambda: __import__("pdf_export").generar_pdf_rrhh(df_rrhh, anios_sel, umbral),
            f"rrhh_{_fecha_hoy}.pdf",
        )
        st.divider()
        if df_rrhh.empty:
            st.warning("No hay archivos de RRHH en la carpeta indicada.")
        else:
            render_rrhh(df_rrhh, anios_sel, umbral)

if tab_f is not None:
    with tab_f:
        render_flujos(df_cobrar, df_deudas)

if tab_libro is not None:
    with tab_libro:
        render_libro_remuneraciones(df_rrhh)
