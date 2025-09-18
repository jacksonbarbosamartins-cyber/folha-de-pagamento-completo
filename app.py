import streamlit as st
import pandas as pd
import sqlite3
from io import BytesIO
from datetime import datetime
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm

DB = "data_final.db"

# -------------------- Database helpers --------------------
def get_conn():
    conn = sqlite3.connect(DB, check_same_thread=False)
    return conn

def init_db():
    conn = get_conn()
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS employees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            cpf TEXT,
            role TEXT,
            salary_bruto REAL,
            benefits REAL,
            other_deductions REAL,
            account_category TEXT,
            created_at TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS costs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT, -- 'direct' or 'indirect' or 'service_cost'
            category TEXT,
            description TEXT,
            amount REAL,
            created_at TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS revenues (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            description TEXT,
            gross_amount REAL,
            deductions REAL,
            category TEXT,
            created_at TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS services (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            description TEXT,
            value REAL,
            created_at TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS service_costs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            service_id INTEGER,
            description TEXT,
            type TEXT, -- 'mão de obra', 'comissão', 'material', etc.
            amount REAL,
            created_at TEXT
        )
    """)
    conn.commit()
    conn.close()

# -------------------- Tax tables & calculations --------------------
INSS_BRACKETS = [
    (1518.00, 0.075),
    (2793.88, 0.09),
    (4190.83, 0.12),
    (8157.41, 0.14),
]

IR_BRACKETS = [
    (2428.80, 0.0, 0.0),
    (2826.65, 0.075, 142.80),
    (3751.05, 0.15, 354.80),
    (4664.68, 0.225, 636.13),
    (float('inf'), 0.275, 869.36),
]

def calc_inss(salary):
    remaining = salary
    prev = 0.0
    contrib = 0.0
    for limit, rate in INSS_BRACKETS:
        if salary > prev:
            taxable = min(remaining, limit - prev)
            contrib += taxable * rate
            prev = limit
            remaining = salary - prev
        else:
            break
    return round(contrib, 2)

def calc_ir(salary_base):
    for limit, rate, ded in IR_BRACKETS:
        if salary_base <= limit:
            ir = salary_base * rate - ded
            return round(max(ir, 0.0), 2)
    return 0.0

# -------------------- PDF helpers (modernized) --------------------
def modern_table_style(header_bg=colors.HexColor("#0B5FFF")):
    return TableStyle([
        ("BACKGROUND", (0,0), (-1,0), header_bg),
        ("TEXTCOLOR", (0,0), (-1,0), colors.white),
        ("ALIGN", (0,0), (-1,-1), "LEFT"),
        ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
        ("FONTSIZE", (0,0), (-1,0), 10),
        ("BOTTOMPADDING", (0,0), (-1,0), 8),
        ("GRID", (0,0), (-1,-1), 0.25, colors.HexColor("#DDDDDD")),
    ])

def zebra_rows(data):
    styles = []
    for i in range(1, len(data)):
        if i % 2 == 1:
            styles.append(("BACKGROUND", (0,i), (-1,i), colors.HexColor("#F8F9FC")))
    return styles

def money(v):
    try:
        return f"R$ {v:,.2f}".replace(",", "TEMP").replace(".", ",").replace("TEMP", ".")
    except:
        return "R$ 0,00"

def generate_holerite_pdf(emp_row):
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4,
                            rightMargin=15*mm, leftMargin=15*mm, topMargin=15*mm, bottomMargin=15*mm)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('title', fontSize=16, alignment=1, textColor=colors.HexColor("#0B5FFF"), leading=18)
    elems = [Paragraph("HOERLITE DE PAGAMENTO", title_style), Spacer(1,8)]
    info = [
        ["Funcionário:", emp_row["name"], "CPF:", emp_row.get("cpf","") or ""],
        ["Cargo:", emp_row.get("role","") or "", "Data:", emp_row.get("created_at","") or ""]
    ]
    t_info = Table(info, colWidths=[40*mm, 70*mm, 25*mm, 45*mm])
    t_info.setStyle(TableStyle([("FONTNAME",(0,0),(-1,-1),"Helvetica"), ("FONTSIZE",(0,0),(-1,-1),9), ("ALIGN",(0,0),(-1,-1),"LEFT")]))
    elems.append(t_info)
    elems.append(Spacer(1,10))

    salary = emp_row["salary_bruto"] or 0.0
    benefits = emp_row["benefits"] or 0.0
    inss = calc_inss(salary)
    base_ir = salary - inss
    ir = calc_ir(base_ir)
    other_ded = emp_row.get("other_deductions",0.0) or 0.0
    liquido = round(salary + benefits - (inss + ir + other_ded),2)

    rows = [
        ["Descrição", "Proventos", "Descontos"],
        ["Salário Bruto", money(salary), ""],
        ["Benefícios", money(benefits), ""],
        ["", "", ""],
        ["INSS", "", money(inss)],
        ["IRRF", "", money(ir)],
        ["Outras Deduções", "", money(other_ded)],
        ["", "", ""],
        ["Total Líquido", money(liquido), ""]
    ]
    t = Table(rows, colWidths=[90*mm, 40*mm, 40*mm])
    style = modern_table_style()
    for cmd in zebra_rows(rows):
        style.add(*cmd)
    style.add("FONTNAME", (0,len(rows)-1), (-1,len(rows)-1), "Helvetica-Bold")
    style.add("FONTSIZE", (0,len(rows)-1), (-1,len(rows)-1), 11)
    style.add("TEXTCOLOR", (0,len(rows)-1), (-1,len(rows)-1), colors.HexColor("#1C7A1C") if liquido>=0 else colors.HexColor("#B00020"))
    t.setStyle(style)
    elems.append(t)
    doc.build(elems)
    buffer.seek(0)
    return buffer

def generate_dre_pdf(dre_dict, period_text="Período: -"):
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=15*mm, leftMargin=15*mm, topMargin=15*mm, bottomMargin=15*mm)
    styles = getSampleStyleSheet()
    elems = []
    title_style = ParagraphStyle('title', fontSize=16, alignment=1, textColor=colors.HexColor("#063A7A"), leading=18)
    elems.append(Paragraph("DEMONSTRAÇÃO DO RESULTADO DO EXERCÍCIO (DRE)", title_style))
    elems.append(Spacer(1,6))
    elems.append(Paragraph(period_text, ParagraphStyle('p', fontSize=9, alignment=1)))
    elems.append(Spacer(1,12))

    rows = [["Item", "Valor"]]
    rb = dre_dict.get("receita_bruta",0.0)
    dr = dre_dict.get("deducoes_receita",0.0)
    rl = rb - dr
    cpv = dre_dict.get("cpv",0.0)
    lb = rl - cpv
    do = dre_dict.get("despesas_operacionais",0.0)
    ro = lb - do
    rf = dre_dict.get("resultado_financeiro",0.0)
    antes_ir = ro + rf
    ircsll = dre_dict.get("ir_csll",0.0)
    lucro = antes_ir - ircsll

    def row_item(label, value, indent=0, bold=False):
        txt = label
        if indent>0:
            txt = ("    "*indent) + txt
        vtxt = money(value)
        return [Paragraph(f"<b>{txt}</b>" if bold else txt, ParagraphStyle('n', fontSize=9)), Paragraph(vtxt, ParagraphStyle('n', fontSize=9, alignment=2))]

    rows.append(row_item("Receita Bruta", rb))
    rows.append(row_item("(-) Deduções da Receita", dr, indent=1))
    rows.append(row_item("= Receita Líquida", rl, indent=0, bold=True))
    rows.append(row_item("(-) Custo dos Serviços/Produtos (CPV)", cpv, indent=0))
    rows.append(row_item("= Lucro Bruto", lb, indent=0, bold=True))
    rows.append(row_item("(-) Despesas Operacionais", do))
    rows.append(row_item("= Resultado Operacional", ro, bold=True))
    rows.append(row_item("(+) Resultado Financeiro", rf))
    rows.append(row_item("= Resultado Antes do IR/CSLL", antes_ir, bold=True))
    rows.append(row_item("(-) IR/CSLL", ircsll))
    rows.append(row_item("= Lucro Líquido", lucro, bold=True))

    t = Table(rows, colWidths=[120*mm, 50*mm], hAlign='LEFT')
    style = modern_table_style(header_bg=colors.HexColor("#063A7A"))
    for cmd in zebra_rows(rows):
        style.add(*cmd)
    style.add("FONTNAME", (0,len(rows)-1), (-1,len(rows)-1), "Helvetica-Bold")
    style.add("FONTSIZE", (0,len(rows)-1), (-1,len(rows)-1), 11)
    style.add("TEXTCOLOR", (0,len(rows)-1), (-1,len(rows)-1), colors.HexColor("#1C7A1C") if lucro>=0 else colors.HexColor("#B00020"))
    t.setStyle(style)
    elems.append(t)
    doc.build(elems)
    buffer.seek(0)
    return buffer

# -------------------- App --------------------
st.set_page_config(page_title="Sistema Folha & DRE - Final", layout="wide")
st.title("📊 Sistema Integrado: Folha, Serviços, Custos e DRE (Final)")

init_db()

tabs = st.tabs(["📑 Folha de Pagamento", "📘 DRE", "⚙️ Custos", "💼 Serviços", "🧾 Custos do Serviço", "📈 Ponto de Equilíbrio"])

with tabs[0]:
    st.header("Folha de Pagamento")
    col1, col2 = st.columns([2,1])
    with col1:
        with st.form("form_employee"):
            name = st.text_input("Nome completo")
            cpf = st.text_input("CPF (opcional)")
            role = st.text_input("Cargo / Função")
            salary_bruto = st.number_input("Salário Bruto (R$)", min_value=0.0, step=100.0)
            benefits = st.number_input("Benefícios (VT/VA/Plano) (R$)", min_value=0.0, step=10.0)
            other_deductions = st.number_input("Outras Deduções (R$)", min_value=0.0, step=10.0)
            account_category = st.selectbox("Categoria contábil (lançamento)", ["Despesas com Pessoal","Despesa Operacional","CPV","Encargos"])
            submitted = st.form_submit_button("Salvar funcionário")
            if submitted and name:
                conn = get_conn()
                c = conn.cursor()
                c.execute("INSERT INTO employees (name, cpf, role, salary_bruto, benefits, other_deductions, account_category, created_at) VALUES (?,?,?,?,?,?,?,?)",
                          (name, cpf, role, salary_bruto, benefits, other_deductions, account_category, datetime.now().strftime('%Y-%m-%d')))
                conn.commit()
                conn.close()
                st.success("Funcionário cadastrado!")
    with col2:
        st.markdown("**Resumo rápido**")
        conn = get_conn()
        df_emp = pd.read_sql_query("SELECT * FROM employees ORDER BY id DESC", conn)
        conn.close()
        if not df_emp.empty:
            st.dataframe(df_emp[["name","role","salary_bruto","benefits","other_deductions","account_category"]])
            sel = st.selectbox("Gerar holerite para", df_emp["name"].tolist())
            if st.button("Gerar Holerite PDF"):
                emp = df_emp[df_emp["name"]==sel].iloc[0].to_dict()
                pdf = generate_holerite_pdf(emp)
                st.download_button("📥 Baixar Holerite", data=pdf, file_name=f"holerite_{emp['name'].replace(' ','_')}.pdf", mime="application/pdf")
with tabs[1]:
    st.header("Demonstração de Resultado do Exercício (DRE)")
    st.markdown("Formato contábil clássico: Receita Bruta → Lucro Líquido")
    conn = get_conn()
    df_rev = pd.read_sql_query("SELECT * FROM revenues", conn)
    df_cost = pd.read_sql_query("SELECT * FROM costs", conn)
    df_emp = pd.read_sql_query("SELECT * FROM employees", conn)
    df_serv = pd.read_sql_query("SELECT * FROM services", conn)
    df_svcost = pd.read_sql_query("SELECT * FROM service_costs", conn)
    conn.close()

    receita_bruta = float(df_rev["gross_amount"].sum()) if not df_rev.empty else 0.0
    receita_servicos = float(df_serv["value"].sum()) if not df_serv.empty else 0.0
    receita_bruta_total = receita_bruta + receita_servicos
    deducoes_receita = float(df_rev["deductions"].sum()) if not df_rev.empty else 0.0
    cpv = float(df_cost[df_cost["kind"]=="direct"]["amount"].sum()) if not df_cost.empty else 0.0
    cpv += float(df_svcost["amount"].sum()) if not df_svcost.empty else 0.0
    despesas_operacionais = float(df_cost[df_cost["kind"]=="indirect"]["amount"].sum()) if not df_cost.empty else 0.0
    payroll_total = float((df_emp["salary_bruto"].sum() + df_emp["benefits"].sum())) if not df_emp.empty else 0.0
    despesas_operacionais += payroll_total

    resultado_financeiro = 0.0
    ir_csll = 0.0

    dre_dict = {
        "receita_bruta": receita_bruta_total,
        "deducoes_receita": deducoes_receita,
        "cpv": cpv,
        "despesas_operacionais": despesas_operacionais,
        "resultado_financeiro": resultado_financeiro,
        "ir_csll": ir_csll,
    }

    st.subheader("Resumo DRE (valores em R$)")
    dre_display = [
        ["Receita Bruta", receita_bruta_total],
        ["(-) Deduções", deducoes_receita],
        ["Receita Líquida", receita_bruta_total - deducoes_receita],
        ["(-) CPV", cpv],
        ["Lucro Bruto", receita_bruta_total - deducoes_receita - cpv],
        ["(-) Despesas Operacionais", despesas_operacionais],
        ["Resultado Operacional", receita_bruta_total - deducoes_receita - cpv - despesas_operacionais],
        ["(+) Resultado Financeiro", resultado_financeiro],
        ["Antes do IR/CSLL", receita_bruta_total - deducoes_receita - cpv - despesas_operacionais + resultado_financeiro],
        ["(-) IR/CSLL", ir_csll],
        ["Lucro Líquido", (receita_bruta_total - deducoes_receita - cpv - despesas_operacionais + resultado_financeiro) - ir_csll]
    ]
    df_dre = pd.DataFrame(dre_display, columns=["Item","Valor"])
    st.dataframe(df_dre.style.format({"Valor":"R$ {:.2f}"}))

    if st.button("📥 Baixar DRE em PDF (estilizado)"):
        pdf = generate_dre_pdf(dre_dict, period_text=f"Período: {datetime.now().strftime('%Y-%m-%d')}")
        st.download_button("Download DRE PDF", data=pdf, file_name="DRE_estilizado.pdf", mime="application/pdf")
with tabs[2]:
    st.header("Custos (Diretos / Indiretos)")
    with st.form("form_cost"):
        kind = st.selectbox("Tipo", ["direct","indirect"])
        category = st.selectbox("Categoria", ["CPV","Despesas Gerais","Depreciação","Energia","Aluguel","Mão de Obra"])
        desc = st.text_input("Descrição")
        amount = st.number_input("Valor (R$)", min_value=0.0, step=10.0)
        sub = st.form_submit_button("Salvar Custo")
        if sub and desc:
            conn = get_conn()
            c = conn.cursor()
            c.execute("INSERT INTO costs (kind, category, description, amount, created_at) VALUES (?,?,?,?,?)",
                      (kind, category, desc, amount, datetime.now().strftime('%Y-%m-%d')))
            conn.commit()
            conn.close()
            st.success("Custo cadastrado!")
    conn = get_conn()
    df_cost = pd.read_sql_query("SELECT * FROM costs ORDER BY id DESC", conn)
    conn.close()
    if not df_cost.empty:
        st.dataframe(df_cost)
with tabs[3]:
    st.header("Serviços (Receita de Serviços)")
    with st.form("form_service"):
        desc = st.text_input("Descrição do Serviço")
        value = st.number_input("Valor do Serviço (R$)", min_value=0.0, step=10.0)
        s = st.form_submit_button("Salvar Serviço")
        if s and desc:
            conn = get_conn()
            c = conn.cursor()
            c.execute("INSERT INTO services (description, value, created_at) VALUES (?,?,?)",
                      (desc, value, datetime.now().strftime('%Y-%m-%d')))
            conn.commit()
            conn.close()
            st.success("Serviço cadastrado!")
    conn = get_conn()
    df_serv = pd.read_sql_query("SELECT * FROM services ORDER BY id DESC", conn)
    conn.close()
    if not df_serv.empty:
        st.dataframe(df_serv)
with tabs[4]:
    st.header("Custos do Serviço (mão de obra, comissão, material...)")
    conn = get_conn()
    df_serv = pd.read_sql_query("SELECT * FROM services", conn)
    conn.close()
    if df_serv.empty:
        st.info("Cadastre um serviço na aba 'Serviços' antes de adicionar custos vinculados.")
    else:
        with st.form("form_service_cost"):
            svc = st.selectbox("Selecione o Serviço", df_serv["description"].tolist())
            svc_id = int(df_serv[df_serv["description"]==svc].iloc[0]["id"])
            typ = st.selectbox("Tipo de custo", ["Mão de obra direta","Comissão","Material Direto","Outros"])
            desc = st.text_input("Descrição do custo")
            amt = st.number_input("Valor (R$)", min_value=0.0, step=10.0)
            submit = st.form_submit_button("Salvar custo do serviço")
            if submit and desc:
                conn = get_conn()
                c = conn.cursor()
                c.execute("INSERT INTO service_costs (service_id, description, type, amount, created_at) VALUES (?,?,?,?,?)",
                          (svc_id, desc, typ, amt, datetime.now().strftime('%Y-%m-%d')))
                conn.commit()
                conn.close()
                st.success("Custo do serviço cadastrado!")
    conn = get_conn()
    df_svcost = pd.read_sql_query("SELECT sc.id, s.description as service, sc.type, sc.description, sc.amount, sc.created_at FROM service_costs sc JOIN services s ON sc.service_id = s.id ORDER BY sc.id DESC", conn)
    conn.close()
    if not df_svcost.empty:
        st.dataframe(df_svcost)
with tabs[5]:
    st.header("Ponto de Equilíbrio (Break-even)")
    col1, col2 = st.columns([2,1])
    conn = get_conn()
    df_rev = pd.read_sql_query("SELECT * FROM revenues", conn)
    df_serv = pd.read_sql_query("SELECT * FROM services", conn)
    df_cost = pd.read_sql_query("SELECT * FROM costs", conn)
    df_emp = pd.read_sql_query("SELECT * FROM employees", conn)
    df_svcost = pd.read_sql_query("SELECT * FROM service_costs", conn)
    conn.close()

    receita_bruta = float(df_rev["gross_amount"].sum()) if not df_rev.empty else 0.0
    receita_servicos = float(df_serv["value"].sum()) if not df_serv.empty else 0.0
    receita_liquida = receita_bruta + receita_servicos - (float(df_rev["deductions"].sum()) if not df_rev.empty else 0.0)
    total_costs = float(df_cost["amount"].sum()) if not df_cost.empty else 0.0
    total_svcosts = float(df_svcost["amount"].sum()) if not df_svcost.empty else 0.0
    total_payroll = float(df_emp["salary_bruto"].sum() + df_emp["benefits"].sum()) if not df_emp.empty else 0.0
    total_fixed_variable = total_costs + total_svcosts + total_payroll

    with col1:
        st.write("Receita Líquida atual: ", money(receita_liquida))
        st.write("Custos totais (fixos + variáveis + mão de obra): ", money(total_fixed_variable))
        valor_equilibrio = st.number_input("Meta / Valor de Equilíbrio (R$)", min_value=0.0, step=100.0)
        if st.button("Calcular"):
            if receita_liquida >= valor_equilibrio:
                st.success("🟢 Receita está acima do ponto de equilíbrio.")
            else:
                st.error("🔴 Receita abaixo do ponto de equilíbrio. Necessário aumentar receita ou reduzir custos.")
            st.bar_chart(pd.DataFrame({"Valores":[receita_liquida, valor_equilibrio]}, index=["Receita Líquida","Equilíbrio"]))
    with col2:
        st.subheader("Resumo de custos e receitas")
        st.write("Receita Bruta (vendas): ", money(receita_bruta))
        st.write("Receita Serviços: ", money(receita_servicos))
        st.write("Total Custos Serviços: ", money(total_svcosts))
        st.write("Total Custos Gerais: ", money(total_costs))
        st.write("Total Folha: ", money(total_payroll))

init_db()