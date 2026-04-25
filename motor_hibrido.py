import sqlite3
import requests
import math
import os
from dotenv import load_dotenv

load_dotenv()

TOKEN_API = os.getenv('TOKEN_API')
DB_NAME = 'brasileirao_fd_avancado.db'

# ==========================================
# 1. MÓDULO DE BANCO DE DADOS E AUDITORIA
# ==========================================
class Database:
    def __init__(self):
        self.conn = sqlite3.connect(DB_NAME)
        self.conn.row_factory = sqlite3.Row

    def salvar_previsao(self, id_api, rodada, m, v, p_m, p_v, p_ex, p_vm, p_e, p_vv):
        cursor = self.conn.cursor()
        try:
            cursor.execute('''
                INSERT INTO previsoes 
                (id_api, rodada, mandante, visitante, prev_m, prev_v, prob_exata, prob_vitoria_m, prob_empate, prob_vitoria_v) 
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (id_api, rodada, m, v, p_m, p_v, p_ex, p_vm, p_e, p_vv))
            self.conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def atualizar_resultado(self, id_api, r_m, r_v):
        cursor = self.conn.cursor()
        cursor.execute("SELECT prob_vitoria_m, prob_empate, prob_vitoria_v, prev_m, prev_v FROM previsoes WHERE id_api = ?", (id_api,))
        row = cursor.fetchone()
        
        if row and r_m is not None and row['prob_vitoria_m'] is not None:
            # Lógica para saber se a inteligência acertou o vencedor (Mercado 1X2)
            prev_resultado = 'M' if row['prob_vitoria_m'] > max(row['prob_empate'], row['prob_vitoria_v']) else \
                             'V' if row['prob_vitoria_v'] > max(row['prob_empate'], row['prob_vitoria_m']) else 'E'
            real_resultado = 'M' if r_m > r_v else 'V' if r_v > r_m else 'E'
            
            acertou_1x2 = (prev_resultado == real_resultado)
            acertou_placar = (row['prev_m'] == r_m and row['prev_v'] == r_v)
            
            cursor.execute('''
                UPDATE previsoes SET real_m=?, real_v=?, status='finalizado', 
                acertou_1x2=?, acertou_placar_exato=? WHERE id_api=?
            ''', (r_m, r_v, acertou_1x2, acertou_placar, id_api))
            self.conn.commit()
            return acertou_1x2
        return None

    def obter_rodadas_pendentes(self):
        cursor = self.conn.cursor()
        cursor.execute("SELECT DISTINCT rodada FROM previsoes WHERE status = 'agendado'")
        return [row['rodada'] for row in cursor.fetchall()]

# ==========================================
# 2. MOTOR HÍBRIDO E POISSON
# ==========================================
class MotorHibridoPro:
    def __init__(self):
        self.db = Database()
        self.headers = {"X-Auth-Token": TOKEN_API}
        self.base_url = "https://api.football-data.org/v4/competitions/BSA/matches"

    def extrair_forca_2025_segundo_turno(self):
        print("[API] Extraindo Forças Históricas (2º Turno 2025)...")
        jogos = requests.get(f"{self.base_url}?season=2025", headers=self.headers).json().get('matches', [])
        stats, t_gols, t_jogos = {}, 0, 0
        
        for j in jogos:
            if j['matchday'] >= 28 and j['status'] == 'FINISHED':
                m, v = j['homeTeam']['shortName'], j['awayTeam']['shortName']
                gm, gv = j['score']['fullTime']['home'], j['score']['fullTime']['away']
                
                if m not in stats: stats[m] = {'j_h': 0, 'gp_h': 0, 'gs_h': 0, 'j_a': 0, 'gp_a': 0, 'gs_a': 0}
                if v not in stats: stats[v] = {'j_h': 0, 'gp_h': 0, 'gs_h': 0, 'j_a': 0, 'gp_a': 0, 'gs_a': 0}
                
                stats[m]['j_h'] += 1; stats[m]['gp_h'] += gm; stats[m]['gs_h'] += gv
                stats[v]['j_a'] += 1; stats[v]['gp_a'] += gv; stats[v]['gs_a'] += gm
                t_gols += (gm + gv); t_jogos += 1
                
        media_liga = (t_gols / t_jogos) / 2 if t_jogos > 0 else 1.2
        return {t: {
            'atk_h': (s['gp_h']/s['j_h'])/media_liga if s['j_h']>0 else 1.0,
            'def_h': (s['gs_h']/s['j_h'])/media_liga if s['j_h']>0 else 1.0,
            'atk_a': (s['gp_a']/s['j_a'])/media_liga if s['j_a']>0 else 1.0,
            'def_a': (s['gs_a']/s['j_a'])/media_liga if s['j_a']>0 else 1.0
        } for t, s in stats.items()}

    def extrair_forca_2026_sqlite(self):
        print("[SQLite] Calculando Momento Atual (Temporada 2026)...")
        cursor = self.db.conn.cursor()
        cursor.execute("SELECT AVG(real_m + real_v) / 2 FROM previsoes WHERE status = 'finalizado'")
        media_liga = cursor.fetchone()[0] or 1.2
        
        cursor.execute("SELECT mandante, COUNT(*) as j, SUM(real_m) as gp, SUM(real_v) as gs FROM previsoes WHERE status = 'finalizado' GROUP BY mandante")
        h_stats = {r['mandante']: r for r in cursor.fetchall()}
        
        cursor.execute("SELECT visitante, COUNT(*) as j, SUM(real_v) as gp, SUM(real_m) as gs FROM previsoes WHERE status = 'finalizado' GROUP BY visitante")
        a_stats = {r['visitante']: r for r in cursor.fetchall()}
        
        forcas = {}
        for t in set(list(h_stats.keys()) + list(a_stats.keys())):
            h = h_stats.get(t, {'j': 1, 'gp': media_liga, 'gs': media_liga})
            a = a_stats.get(t, {'j': 1, 'gp': media_liga, 'gs': media_liga})
            forcas[t] = {
                'atk_h': (h['gp']/h['j'])/media_liga if h['j']>0 else 1.0,
                'def_h': (h['gs']/h['j'])/media_liga if h['j']>0 else 1.0,
                'atk_a': (a['gp']/a['j'])/media_liga if a['j']>0 else 1.0,
                'def_a': (a['gs']/a['j'])/media_liga if a['j']>0 else 1.0
            }
        return forcas, media_liga

    def mesclar_forcas(self, f_25, f_26):
        print("[Inteligência] Mesclando pesos (60% Atual / 40% Histórico)...")
        finais = {}
        for t, d26 in f_26.items():
            d25 = f_25.get(t, {'atk_h': 1.0, 'def_h': 1.0, 'atk_a': 1.0, 'def_a': 1.0})
            finais[t] = {
                'atk_h': (d26['atk_h'] * 0.6) + (d25['atk_h'] * 0.4),
                'def_h': (d26['def_h'] * 0.6) + (d25['def_h'] * 0.4),
                'atk_a': (d26['atk_a'] * 0.6) + (d25['atk_a'] * 0.4),
                'def_a': (d26['def_a'] * 0.6) + (d25['def_a'] * 0.4),
            }
        return finais

    def auditar_rodadas_passadas(self):
        pendentes = self.db.obter_rodadas_pendentes()
        if not pendentes: return
        
        print(f"\n[Auditoria] Verificando resultados finais das rodadas: {pendentes}...")
        for rd in pendentes:
            jogos = requests.get(f"{self.base_url}?matchday={rd}", headers=self.headers).json().get('matches', [])
            for j in jogos:
                if j['status'] == 'FINISHED':
                    self.db.atualizar_resultado(j['id'], j['score']['fullTime']['home'], j['score']['fullTime']['away'])

    def gerar_rodada(self, rodada, forcas, media_liga):
        print(f"\n--- GERANDO PREVISÕES: RODADA {rodada} ---")
        jogos = requests.get(f"{self.base_url}?matchday={rodada}", headers=self.headers).json().get('matches', [])
        if not jogos: jogos = requests.get(f"{self.base_url}?status=SCHEDULED", headers=self.headers).json().get('matches', [])[:10]

        for j in jogos:
            id_api = j['id']
            m, v = j['homeTeam']['shortName'], j['awayTeam']['shortName']
            
            fm = forcas.get(m, {'atk_h': 1.0, 'def_h': 1.0})
            fv = forcas.get(v, {'atk_a': 1.0, 'def_a': 1.0})
            
            lambda_m = fm['atk_h'] * fv['def_a'] * media_liga * 1.15
            lambda_v = fv['atk_a'] * fm['def_h'] * media_liga
            
            pm = [(math.exp(-lambda_m) * (lambda_m**k)) / math.factorial(k) for k in range(6)]
            pv = [(math.exp(-lambda_v) * (lambda_v**k)) / math.factorial(k) for k in range(6)]
            
            g_m, g_v = pm.index(max(pm)), pv.index(max(pv))
            p_ex = pm[g_m] * pv[g_v]
            p_vm = sum(pm[x] * pv[y] for x in range(6) for y in range(6) if x > y)
            p_e  = sum(pm[x] * pv[y] for x in range(6) for y in range(6) if x == y)
            p_vv = sum(pm[x] * pv[y] for x in range(6) for y in range(6) if x < y)
            
            salvo = self.db.salvar_previsao(id_api, rodada, m, v, g_m, g_v, p_ex, p_vm, p_e, p_vv)
            
            if salvo:
                print(f"[NOVO] ⚽ {m.ljust(15)} {g_m} x {g_v} {v.rjust(15)} | Casa: {p_vm*100:4.1f}% | Fora: {p_vv*100:4.1f}%")
            else:
                print(f"[ OK ] ⚽ {m.ljust(15)} {g_m} x {g_v} {v.rjust(15)} (Já processado no banco)")

    def executar(self):
        try:
            # 1. Audita o que passou (atualiza resultados reais no banco)
            self.auditar_rodadas_passadas()
            
            # 2. Puxa as métricas (2025 + 2026)
            f_25 = self.extrair_forca_2025_segundo_turno()
            f_26, media_liga_26 = self.extrair_forca_2026_sqlite()
            
            # 3. Mescla as forças
            f_final = self.mesclar_forcas(f_25, f_26)
            
            # --- AJUSTE AQUI: LÓGICA DE PRÓXIMA RODADA ---
            cursor = self.db.conn.cursor()
            # Busca a maior rodada que já tem previsão no banco
            cursor.execute("SELECT MAX(rodada) FROM previsoes WHERE prob_vitoria_m IS NOT NULL")
            ultima_rodada_prevista = cursor.fetchone()[0]
            
            # Se não houver previsões ainda, começamos da 12 (conforme seu histórico)
            proxima_rodada = (ultima_rodada_prevista + 1) if ultima_rodada_prevista else 12
            
            # 4. Gera a rodada calculada dinamicamente
            self.gerar_rodada(proxima_rodada, f_final, media_liga_26)
            
        except Exception as e:
            print(f"[ERRO FATAL] {e}")

if __name__ == "__main__":
    app = MotorHibridoPro()
    app.executar()