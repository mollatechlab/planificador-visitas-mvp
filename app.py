import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from io import BytesIO

st.set_page_config(page_title="Planificador de Visitas MVP", layout="wide")

st.title("📅 Planificador de Visitas - MVP")
st.markdown("**Demo para automatizar el plan de visitas comerciales** (segmentación A/B/C/P + rutas)")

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
    st.info("Puedes usar el CSV limpio de Carolina y Santos (descárgalo si lo tienes o genera uno).")
    uploaded = st.file_uploader("Sube Excel o CSV de clientes", type=["xlsx", "xls", "csv"])
    if uploaded is not None:
        if uploaded.name.endswith('.csv'):
            df_all = pd.read_csv(uploaded)
        else:
            df_all = pd.read_excel(uploaded)
        st.success(f"Datos cargados: {len(df_all)} clientes")
    else:
        st.stop()

# --- Sidebar: Parameters ---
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
        
        for _, client in visitables.iterrows():
            visitas_restantes = int(client['visitas_necesarias'])
            ruta = str(client.get('ruta', ''))
            
            for _ in range(visitas_restantes):
                candidates = [d for d in plan_days if daily_count[d] < max_visits_day]
                if not candidates:
                    break
                if prefer_routes and ruta and ruta != 'nan':
                    preferred = [d for d in candidates if any(str(c.get('ruta','')) == ruta for c in daily_load[d])]
                    if preferred:
                        candidates = preferred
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
        total_visits = len(agenda_df)
        clients_covered = agenda_df['Cliente'].nunique() if not agenda_df.empty else 0
        
        st.success(f"✅ Plan generado: **{total_visits}** visitas a **{clients_covered}** clientes en {len(plan_days)} días laborables")
        
        col1, col2, col3 = st.columns(3)
        col1.metric("Visitas totales", total_visits)
        col2.metric("Clientes cubiertos", clients_covered)
        col3.metric("Promedio visitas/día", f"{total_visits / max(len(plan_days),1):.1f}")
        
        st.subheader("📋 Agenda de Visitas")
        if not agenda_df.empty:
            st.dataframe(agenda_df, use_container_width=True, height=400)
            daily_summary = agenda_df.groupby('Fecha').size().reset_index(name='Visitas')
            st.subheader("📊 Carga por día")
            st.bar_chart(daily_summary.set_index('Fecha'))
            
            output = BytesIO()
            with pd.ExcelWriter(output, engine='openpyxl') as writer:
                agenda_df.to_excel(writer, sheet_name='Agenda', index=False)
                visitables[['codigo', 'nombre_comercial', 'localidad', 'ruta', 'tipo', 'visitas_necesarias']].to_excel(
                    writer, sheet_name='Clientes Planificados', index=False)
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
    st.dataframe(df[cols_to_show].head(300), use_container_width=True, height=300)
else:
    st.dataframe(df.head(100), use_container_width=True)

st.caption("MVP para demostración. Parámetros configurables. Lógica extensible con optimización de rutas y geolocalización.")
