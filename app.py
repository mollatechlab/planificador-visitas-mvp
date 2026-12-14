import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from io import BytesIO

st.set_page_config(page_title="Planificador de Visitas MVP", layout="wide")

# --- Password protection ---
def check_password():
    def password_entered():
        if st.session_state.get("password") == "ITVSI":
            st.session_state["password_correct"] = True
            if "password" in st.session_state:
                del st.session_state["password"]
        else:
            st.session_state["password_correct"] = False

    if "password_correct" not in st.session_state:
        st.title("🔐 Acceso restringido")
        st.text_input("Introduce la contraseña", type="password", on_change=password_entered, key="password")
        st.stop()
    elif not st.session_state["password_correct"]:
        st.title("🔐 Acceso restringido")
        st.text_input("Introduce la contraseña", type="password", on_change=password_entered, key="password")
        st.error("Contraseña incorrecta")
        st.stop()
    return True

check_password()

# --- Main app ---
st.title("📅 Planificador de Visitas - MVP")
st.markdown("**Demo para automatizar el plan de visitas comerciales** (segmentación A/B/C/P + rutas)")

# Approximate coordinates for main localities
LOCALIDAD_COORDS = {
    "VALENCIA": (39.4699, -0.3763),
    "ALFAFAR": (39.4233, -0.3898),
    "BENETUSER": (39.4250, -0.3961),
    "CATARROJA": (39.4000, -0.4000),
    "TORRENT": (39.4361, -0.4653),
    "SILLA": (39.3619, -0.4122),
    "PAIPORTA": (39.4281, -0.4177),
    "MASSANASA": (39.4083, -0.3986),
    "ALDAIA": (39.4639, -0.4606),
    "PICASSENT": (39.3617, -0.4617),
    "DENIA": (38.8408, 0.1057),
    "GANDIA": (38.9667, -0.1833),
    "ALCOY": (38.7055, -0.4743),
    "CALPE": (38.6457, 0.0494),
    "ALZIRA": (39.1517, -0.4350),
    "CARLET": (39.2267, -0.5217),
    "PATERNA": (39.5028, -0.4406),
    "MISLATA": (39.4750, -0.4181),
    "BURJASSOT": (39.5097, -0.4111),
    "MANISES": (39.4917, -0.4611),
    "QUART DE POBLET": (39.4833, -0.4417),
    "CASTELLON": (39.9864, -0.0513),
    "VILLAJOYOSA": (38.5072, -0.2328),
    "BENICARLO": (40.4167, 0.4167),
    "PEGO": (38.8417, -0.1167),
    "OLIVA": (38.9194, -0.1214),
    "BENIPARREL": (39.3833, -0.4111),
    "ALCASSER": (39.3667, -0.4417),
    "ALMUSSAFES": (39.2917, -0.4167),
    "BENIFAIO": (39.2833, -0.4250),
    "SEDAVI": (39.4250, -0.3833),
    "MELIANA": (39.5278, -0.3486),
    "PUZOL": (39.6167, -0.3000),
    "MASSAMAGREL": (39.5667, -0.3333),
    "RAFELBUNYOL": (39.5917, -0.3333),
    "FOIOS": (39.5389, -0.3569),
    "MUSEROS": (39.5667, -0.3417),
    "VINAROZ": (40.4700, 0.4740),
    "ALCOCÉBER": (40.2500, 0.2833),
    "OROPESA": (40.0917, 0.1333),
    "PEÑISCOLA": (40.3583, 0.4083),
    "TORREBLANCA": (40.2167, 0.2000),
}

def get_coords(localidad):
    if not localidad or pd.isna(localidad):
        return None
    loc = str(localidad).strip().upper()
    return LOCALIDAD_COORDS.get(loc)

# --- Load data ---
@st.cache_data
def load_data():
    try:
        return pd.read_csv("clientes_limpios.csv")
    except Exception:
        return pd.DataFrame()

df_all = load_data()

if df_all.empty:
    st.warning("⚠️ No se cargaron datos automáticos. Sube el archivo de clientes para continuar.")
    uploaded = st.file_uploader("Sube Excel o CSV de clientes", type=["xlsx", "xls", "csv"])
    if uploaded is not None:
        if uploaded.name.endswith('.csv'):
            df_all = pd.read_csv(uploaded)
        else:
            df_all = pd.read_excel(uploaded)
        st.success(f"Datos cargados: {len(df_all)} clientes")
    else:
        st.stop()

# --- Sidebar ---
st.sidebar.header("⚙️ Parámetros configurables")

comerciales = sorted(df_all['comercial'].dropna().unique().tolist()) if 'comercial' in df_all.columns else ['Todos']
comercial_sel = st.sidebar.selectbox("Comercial", ["Todos"] + comerciales)

df = df_all.copy()
if comercial_sel != "Todos" and 'comercial' in df.columns:
    df = df[df['comercial'] == comercial_sel]

st.sidebar.subheader("Frecuencia de visita (semanas)")
freq_a = st.sidebar.number_input("Tipo A (alto valor)", min_value=1, max_value=12, value=4)
freq_b = st.sidebar.number_input("Tipo B", min_value=1, max_value=16, value=6)
freq_c = st.sidebar.number_input("Tipo C (bajo valor)", min_value=1, max_value=24, value=8)
freq_p = st.sidebar.number_input("Tipo P (potencial)", min_value=1, max_value=24, value=10)

st.sidebar.subheader("Planificación")
horizon_weeks = st.sidebar.slider("Horizonte del plan (semanas)", 4, 26, 12)
max_visits_day = st.sidebar.slider("Máximo visitas por día", 4, 15, 8)
prefer_routes = st.sidebar.checkbox("Agrupar preferentemente por Ruta el mismo día", value=True)
start_date = st.sidebar.date_input("Fecha inicio del plan", datetime.today() + timedelta(days=1))

st.sidebar.subheader("Días laborables")
working_days = st.sidebar.multiselect(
    "Días de trabajo",
    ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"],
    default=["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"]
)

priority_map = {"A": 1, "B": 2, "C": 3, "P": 4}
freq_map = {"A": freq_a, "B": freq_b, "C": freq_c, "P": freq_p}

if st.button("🚀 Generar Plan de Visitas", type="primary"):
    with st.spinner("Generando plan..."):
        visitables = df[df.get('visitable', True) == True].copy()
        visitables = visitables[visitables['tipo'].isin(['A', 'B', 'C', 'P'])]
        
        if visitables.empty:
            st.warning("No hay clientes visitables con tipo válido (A/B/C/P).")
            st.stop()
        
        visitables['freq_semanas'] = visitables['tipo'].map(freq_map)
        visitables['visitas_necesarias'] = np.ceil(horizon_weeks / visitables['freq_semanas']).astype(int)
        visitables['prioridad'] = visitables['tipo'].map(priority_map)
        visitables = visitables.sort_values(['prioridad', 'ruta', 'nombre_comercial'])
        
        day_names = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
        working_indices = [day_names.index(d) for d in working_days]
        
        plan_days = []
        current = datetime.combine(start_date, datetime.min.time())
        while len(plan_days) < horizon_weeks * len(working_days):
            if current.weekday() in working_indices:
                plan_days.append(current)
            current += timedelta(days=1)
            if len(plan_days) > 250:
                break
        
        daily_load = {d: [] for d in plan_days}
        daily_count = {d: 0 for d in plan_days}
        daily_clients = {d: set() for d in plan_days}  # Track clients already scheduled each day
        
        for _, client in visitables.iterrows():
            visitas_restantes = int(client['visitas_necesarias'])
            ruta = str(client.get('ruta', ''))
            client_id = str(client.get('codigo', client['nombre_comercial']))
            
            assigned_days = []
            for i in range(visitas_restantes):
                # Candidates: days with capacity AND client not already scheduled that day
                candidates = [
                    d for d in plan_days 
                    if daily_count[d] < max_visits_day and client_id not in daily_clients[d]
                ]
                if not candidates:
                    break
                
                # Prefer route grouping if enabled
                if prefer_routes and ruta and ruta != 'nan':
                    preferred = [
                        d for d in candidates 
                        if any(str(c.get('ruta', '')) == ruta for c in daily_load[d])
                    ]
                    if preferred:
                        candidates = preferred
                
                # Prefer spreading visits (avoid consecutive if possible)
                if assigned_days:
                    last_assigned = max(assigned_days)
                    min_gap = max(1, int(client['freq_semanas'] * 5 * 0.7))  # rough working days gap
                    spaced = [d for d in candidates if (d - last_assigned).days >= min_gap]
                    if spaced:
                        candidates = spaced
                
                best_day = min(candidates, key=lambda d: daily_count[d])
                
                daily_load[best_day].append({
                    'codigo': client.get('codigo', ''),
                    'nombre': client['nombre_comercial'],
                    'localidad': client.get('localidad', ''),
                    'ruta': ruta,
                    'tipo': client['tipo'],
                    'observaciones': client.get('observaciones', '')
                })
                daily_count[best_day] += 1
                daily_clients[best_day].add(client_id)
                assigned_days.append(best_day)
        
        agenda = []
        for day in sorted(daily_load.keys()):
            for v in daily_load[day]:
                agenda.append({
                    'Fecha': day.strftime('%Y-%m-%d'),
                    'Día': day.strftime('%A'),
                    'Código': v['codigo'],
                    'Cliente': v['nombre'],
                    'Localidad': v['localidad'],
                    'Ruta': v['ruta'],
                    'Tipo': v['tipo'],
                    'Observaciones': v['observaciones']
                })
        
        agenda_df = pd.DataFrame(agenda)
        st.session_state['agenda_df'] = agenda_df
        st.session_state['plan_generated'] = True

# Show results if plan exists
if st.session_state.get('plan_generated') and 'agenda_df' in st.session_state:
    agenda_df = st.session_state['agenda_df']
    total_visits = len(agenda_df)
    clients_covered = agenda_df['Cliente'].nunique() if not agenda_df.empty else 0
    plan_days_count = agenda_df['Fecha'].nunique() if not agenda_df.empty else 0
    
    st.success(f"✅ Plan generado: **{total_visits}** visitas a **{clients_covered}** clientes en {plan_days_count} días laborables")
    
    col1, col2, col3 = st.columns(3)
    col1.metric("Visitas totales", total_visits)
    col2.metric("Clientes cubiertos", clients_covered)
    col3.metric("Promedio visitas/día", f"{total_visits / max(plan_days_count,1):.1f}")
    
    st.subheader("📋 Agenda de Visitas")
    if not agenda_df.empty:
        st.dataframe(agenda_df, use_container_width=True, height=350)
        
        # --- MAPA POR DÍA ---
        st.subheader("🗺️ Mapa de la ruta del día")
        fechas_disponibles = sorted(agenda_df['Fecha'].unique())
        dia_sel = st.selectbox("Selecciona un día para ver el mapa", fechas_disponibles)
        
        dia_df = agenda_df[agenda_df['Fecha'] == dia_sel].copy()
        map_data = []
        for _, row in dia_df.iterrows():
            coords = get_coords(row['Localidad'])
            if coords:
                map_data.append({
                    'lat': coords[0],
                    'lon': coords[1],
                    'Cliente': row['Cliente'],
                    'Localidad': row['Localidad'],
                    'Tipo': row['Tipo'],
                    'Ruta': row['Ruta']
                })
        
        if map_data:
            map_df = pd.DataFrame(map_data)
            st.map(map_df[['lat', 'lon']], zoom=10, use_container_width=True)
            st.caption(f"Día {dia_sel}: {len(dia_df)} visitas · {len(map_data)} con ubicación en el mapa")
            st.write("**Orden sugerido de visitas (por aparición):**")
            st.dataframe(dia_df[['Cliente', 'Localidad', 'Ruta', 'Tipo']], use_container_width=True, hide_index=True)
        else:
            st.info("No hay coordenadas disponibles para las localidades de este día.")
        
        # Export
        output = BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            agenda_df.to_excel(writer, sheet_name='Agenda', index=False)
        st.download_button(
            label="⬇️ Descargar Plan en Excel",
            data=output.getvalue(),
            file_name=f"Plan_Visitas_{comercial_sel}_{start_date}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
    else:
        st.info("No se asignaron visitas. Revisa parámetros o datos.")

st.divider()
st.subheader("👥 Clientes cargados")
cols_to_show = [c for c in ['codigo', 'nombre_comercial', 'localidad', 'ruta', 'tipo', 'observaciones', 'visitable'] if c in df.columns]
if cols_to_show:
    st.dataframe(df[cols_to_show].head(300), use_container_width=True, height=250)

st.caption("MVP para demostración. Acceso protegido. Sin clientes repetidos el mismo día. Incluye mapa aproximado por día.")
