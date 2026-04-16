import streamlit as st
import pandas as pd
import sqlite3
from motor_hibrido import MotorHibridoPro 

DB_NAME = 'brasileirao_fd_avancado.db'

# Configuração da página
st.set_page_config(page_title="Preditor Brasileirão Pro", layout="wide")
st.title("⚽ Dashboard Híbrido - Brasileirão 2026")

# Função para buscar dados do banco
def carregar_dados(query):
    conn = sqlite3.connect(DB_NAME)
    df = pd.read_sql_query(query, conn)
    conn.close()
    return df

# Criando as 3 Abas
aba_previsoes, aba_dashboard, aba_controle = st.tabs([
    "📅 Próximos Jogos (Previsões)", 
    "📊 Dashboard de Acertos", 
    "⚙️ Executar Algoritmo"
])

# ==========================================
# ABA 1: PREVISÕES AGENDADAS
# ==========================================
with aba_previsoes:
    st.header("Próximas Previsões (Status: Agendado)")
    df_agendados = carregar_dados("SELECT rodada, mandante, prev_m, prev_v, visitante, prob_vitoria_m, prob_empate, prob_vitoria_v, prob_exata FROM previsoes WHERE status = 'agendado' ORDER BY rodada ASC")
    
    if not df_agendados.empty:
        # Formatando as porcentagens para ficar bonito na tela
        df_agendados['prob_vitoria_m'] = (df_agendados['prob_vitoria_m'] * 100).map("{:.1f}%".format)
        df_agendados['prob_empate'] = (df_agendados['prob_empate'] * 100).map("{:.1f}%".format)
        df_agendados['prob_vitoria_v'] = (df_agendados['prob_vitoria_v'] * 100).map("{:.1f}%".format)
        df_agendados['prob_exata'] = (df_agendados['prob_exata'] * 100).map("{:.1f}%".format)
        
        # Renomeando colunas para exibição
        df_agendados.columns = ['Rodada', 'Mandante', 'Gols (M)', 'Gols (V)', 'Visitante', 'Chance Casa (1)', 'Chance Empate (X)', 'Chance Fora (2)', 'Confiança Placar Exato']
        
        st.dataframe(df_agendados, use_container_width=True, hide_index=True)
    else:
        st.info("Não há jogos agendados no momento. Vá na aba 'Executar Algoritmo'.")

# ==========================================
# ABA 2: DASHBOARD DE ACERTOS E ERROS
# ==========================================
with aba_dashboard:
    st.header("Histórico e Precisão do Modelo")
    
    # Busca totais no banco
    df_totais = carregar_dados("SELECT COUNT(*) as total, SUM(acertou_1x2) as acertos_1x2, SUM(acertou_placar_exato) as acertos_placar FROM previsoes WHERE status = 'finalizado' AND prob_vitoria_m IS NOT NULL")
    
    if not df_totais.empty and df_totais['total'][0] > 0:
        total = df_totais['total'][0]
        acertos_1x2 = df_totais['acertos_1x2'][0] or 0
        acertos_placar = df_totais['acertos_placar'][0] or 0
        
        taxa_1x2 = (acertos_1x2 / total) * 100
        taxa_placar = (acertos_placar / total) * 100
        
        # Criando cards (Métricas) visuais
        col1, col2, col3 = st.columns(3)
        col1.metric(label="Total de Jogos Previstos", value=total)
        col2.metric(label="Precisão (Mercado 1X2)", value=f"{taxa_1x2:.1f}%", delta=f"{acertos_1x2} Acertos")
        col3.metric(label="Cravou Placar Exato", value=f"{taxa_placar:.1f}%", delta=f"{acertos_placar} Acertos")
        
        st.divider()
        st.subheader("Últimos Jogos Finalizados")
        df_finalizados = carregar_dados("SELECT rodada, mandante, real_m, real_v, visitante, acertou_1x2 FROM previsoes WHERE status = 'finalizado' AND prob_vitoria_m IS NOT NULL ORDER BY rodada DESC LIMIT 20")
        
        # Mapeando True/False para Emojis
        df_finalizados['acertou_1x2'] = df_finalizados['acertou_1x2'].apply(lambda x: "✅ Acertou" if x == 1 else "❌ Errou")
        df_finalizados.columns = ['Rodada', 'Mandante', 'Gols Reais (M)', 'Gols Reais (V)', 'Visitante', 'Status do Algoritmo']
        
        st.dataframe(df_finalizados, use_container_width=True, hide_index=True)
    else:
        st.info("O modelo ainda não tem histórico de jogos finalizados com previsões feitas.")

# ==========================================
# ABA 3: EXECUÇÃO DO MOTOR
# ==========================================
with aba_controle:
    st.header("Painel de Controle do Back-end")
    st.write("Clique no botão abaixo para rodar o motor híbrido. Ele irá auditar a rodada anterior, atualizar as forças e gerar os próximos 10 jogos.")
    
    if st.button("🚀 Rodar Motor Híbrido", type="primary"):
        with st.spinner("Conectando à API Football-Data, cruzando dados históricos e calculando Poisson... Isso pode levar alguns segundos."):
            try:
                # Instancia e roda o código que você já tinha construído!
                app = MotorHibridoPro()
                app.executar()
                
                st.success("✅ Algoritmo executado com sucesso! O banco de dados foi atualizado.")
                st.balloons() # Animação de sucesso na tela
            except Exception as e:
                st.error(f"Ocorreu um erro durante a execução: {e}")