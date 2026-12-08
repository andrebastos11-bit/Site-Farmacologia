import json
import os
import re
import sys
import tempfile
import pandas as pd


EXCEL = "medicamentos.xlsx"
SAIDA = "medicamentos.json"


# =========================================================
# MAPEAMENTO EXCEL -> JSON
# =========================================================

MAPEAMENTO = {
    "id_medrelance": "id_medrelance",
    "numero_registo": "numero_registo",
    "Nome do medicamento": "nome_medicamento",
    "Substância ativa": "substancia_ativa",
    "Forma Farmacêutica": "forma_farmaceutica",
    "Dosagem": "dosagem",
    "Indicação terapêutica": "indicacao_terapeutica",
    "Posologia e modo de administração": "posologia",
    "Contra-indicações": "contra_indicacoes",
    "Advertências e precauções especiais de utilização": "advertencias",
    "Interacções medicamentosas e outras formas de interacção": "interacoes",
    "Gravidez e aleitamento": "gravidez_aleitamento",
    "Efeitos sobre a capacidade de conduzir e utilizar máquinas": "conducao_maquinas",
    "Efeitos indesejáveis": "efeitos_indesejaveis",
    "Sobredosagem": "sobredosagem",
    "Grupo Farmacoteraêutico": "grupo_farmacoterapeutico",
    "ATC": "atc",
    "Propriedades farmacodinâmicas": "propriedades_farmacodinamicas",
    "Alvo terapêutico": "alvo_terapeutico",
    "Propriedades farmacocinéticas": "propriedades_farmacocineticas",
    "Lista dos excipientes": "excipientes",
    "Incompatibilidades": "incompatibilidades",
    "Precauções especiais de conservação": "conservacao",
    "Instruções de utilização e manipulação": "instrucoes_utilizacao",

    # Imagem
    "foto": "foto",

    # Vídeos
    "video_farmacodinamica": "video_farmacodinamica",
    "video_farmacocinetica": "video_farmacocinetica",

    # Resumo do Trading Card
    "indicacao_resumida": "indicacao_resumida",
    "idade_minima": "idade_minima",

    # Informação farmacêutica adicional
    "composicao": "composicao",
    "descricao_forma_farmaceutica": "descricao_forma_farmaceutica",
    "classificacao_dispensa": "classificacao_dispensa",
    "apresentacoes_embalagem": "apresentacoes_embalagem",
    "Titular da AIM": "titular_aim",
    "Logótipo": "logo_laboratorio",
}


# =========================================================
# COLUNAS DOS NÍVEIS ATC
# =========================================================

COLUNAS_NIVEIS = [
    "1º Nível",
    "2º Nível",
    "3º Nível",
    "4º Nível",
    "5º Nível"
]


PADRAO_NIVEL = re.compile(
    r"^([A-Z][0-9A-Z]*)\s*[-–—:]\s*(.+)$"
)


# =========================================================
# LIMPEZA
# =========================================================

def limpar(valor):

    if valor is None:
        return ""

    if isinstance(valor, float) and pd.isna(valor):
        return ""

    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))

    return str(valor)


# =========================================================
# ANALISAR NÍVEL ATC
# =========================================================

def analisar_nivel(texto):

    texto = limpar(texto).replace("\xa0", " ").strip()

    if not texto:
        return None

    if texto.startswith(("Sem ", "A confirmar")):
        return None

    resultado = PADRAO_NIVEL.match(texto)

    if not resultado:
        if re.fullmatch(r"[A-Z][0-9A-Z]*", texto):
            return {"codigo": texto, "nome": ""}
        return None

    return {
        "codigo": resultado.group(1),
        "nome": resultado.group(2).strip()
    }


# =========================================================
# CONVERTER
# =========================================================

def converter():

    print(f"A ler '{EXCEL}'...")

    try:

        df = pd.read_excel(
            EXCEL,
            header=0,
            dtype=object,
            keep_default_na=False
        )

    except FileNotFoundError:

        sys.exit(
            f"ERRO: Não foi encontrado '{EXCEL}'."
        )


    # Limpar nomes das colunas
    df.columns = [
        str(coluna).strip()
        for coluna in df.columns
    ]


    # =====================================================
    # COLUNAS OBRIGATÓRIAS
    # =====================================================

    colunas_obrigatorias = (
        [
            "id_medrelance",
            "numero_registo",
            "Nome do medicamento",
            "foto",
            "ATC"
        ]
        + COLUNAS_NIVEIS
    )


    em_falta = [
        coluna
        for coluna in colunas_obrigatorias
        if coluna not in df.columns
    ]


    if em_falta:

        sys.exit(
            "ERRO - Colunas em falta no Excel: "
            + ", ".join(em_falta)
        )

    # Validar todos os IDs antes de construir ou escrever qualquer JSON.
    erros_ids = []
    linhas_por_id = {}
    for indice, linha in df.iterrows():
        if all(not limpar(valor).strip() for valor in linha):
            continue
        valor = linha["id_medrelance"]
        numero_linha = indice + 2
        if not isinstance(valor, str) or not valor:
            erros_ids.append(f"Linha {numero_linha}: id_medrelance vazio ou não é texto.")
        elif not re.fullmatch(r"MED-[0-9]{6}", valor):
            erros_ids.append(f"Linha {numero_linha}: id_medrelance inválido: {valor!r}.")
        else:
            linhas_por_id.setdefault(valor, []).append(numero_linha)

    for identificador, linhas in linhas_por_id.items():
        if len(linhas) > 1:
            erros_ids.append(
                f"ID duplicado {identificador}: linhas "
                + ", ".join(str(linha) for linha in linhas) + "."
            )
    if erros_ids:
        sys.exit("ERRO - IDs inválidos:\n" + "\n".join(erros_ids))


    # =====================================================
    # COLUNAS OPCIONAIS
    # =====================================================

    colunas_opcionais = [
        "video_farmacodinamica",
        "video_farmacocinetica",
        "indicacao_resumida",
        "idade_minima",
        "composicao",
        "descricao_forma_farmaceutica",
        "classificacao_dispensa",
        "Titular da AIM",
        "Logótipo"
    ]


    for coluna in colunas_opcionais:

        if coluna not in df.columns:

            print(
                f"AVISO: A coluna opcional "
                f"'{coluna}' não existe no Excel."
            )


    # =====================================================
    # REGISTOS
    # =====================================================

    registos = []
    avisos = []
    idades_nao_disponiveis = 0
    erros_niveis = []


    for indice, linha in df.iterrows():

        # Ignorar apenas linhas inteiramente vazias; linhas incompletas são
        # conservadas e produzem os avisos habituais.
        if all(not limpar(valor).strip() for valor in linha):
            continue

        registo = {}


        # Dados principais
        for coluna_excel, campo_json in MAPEAMENTO.items():

            registo[campo_json] = limpar(
                linha.get(coluna_excel, "")
            )

        # Espaços exteriores não fazem parte do código e impedem a comparação ATC.
        registo["atc"] = registo["atc"].strip()
        if registo["atc"].upper() == "N/A":
            registo["atc"] = ""
        registo["numero_registo"] = registo["numero_registo"].rstrip("\t")


        # =================================================
        # NÍVEIS ATC
        # =================================================

        niveis = [
            analisar_nivel(
                linha.get(coluna, "")
            )
            for coluna in COLUNAS_NIVEIS
        ]


        for k, coluna in enumerate(COLUNAS_NIVEIS):
            valor_original = limpar(linha.get(coluna, "")).strip()
            if valor_original and niveis[k] is None:
                erros_niveis.append(
                    f"Linha {indice + 2}, {coluna}: valor ATC não preservado: {valor_original!r}."
                )


        registo["atc_niveis"] = niveis


        # =================================================
        # VERIFICAÇÃO ATC
        # =================================================

        atc = registo.get("atc", "")


        for k, nivel in enumerate(niveis):

            if (
                nivel
                and atc
                and not atc.startswith(
                    nivel["codigo"]
                )
            ):

                avisos.append(
                    f"Linha {indice + 2} "
                    f"({registo.get('nome_medicamento', '')}): "
                    f"nível {k + 1} '{nivel['codigo']}' "
                    f"não corresponde ao ATC '{atc}'"
                )


        # =================================================
        # VERIFICAÇÕES
        # =================================================

        if not registo.get("nome_medicamento"):

            avisos.append(
                f"Linha {indice + 2}: "
                "sem nome de medicamento"
            )


        if not registo.get("numero_registo"):

            avisos.append(
                f"Linha {indice + 2} "
                f"({registo.get('nome_medicamento', '')}): "
                "sem número de registo"
            )


        if not registo.get("foto"):

            avisos.append(
                f"Linha {indice + 2} "
                f"({registo.get('nome_medicamento', '')}): "
                "sem imagem"
            )


        # =================================================
        # VALIDAÇÃO DA IDADE MÍNIMA
        # =================================================

        idade = registo.get(
            "idade_minima",
            ""
        )


        if idade == "Não Disponível":

            idades_nao_disponiveis += 1

        elif idade:

            if not idade.isdigit():

                avisos.append(
                    f"Linha {indice + 2} "
                    f"({registo.get('nome_medicamento', '')}): "
                    f"idade_minima '{idade}' não é um número inteiro."
                )


        classificacao = registo.get("classificacao_dispensa", "").strip().upper()
        if classificacao and classificacao not in {"MSRM", "MNSRM", "MNSRM-EF"}:
            avisos.append(
                f"Linha {indice + 2} ({registo.get('nome_medicamento', '')}): "
                f"classificacao_dispensa '{classificacao}' inválida; "
                "usar MSRM, MNSRM ou MNSRM-EF."
            )
        registos.append(registo)


    # =====================================================
    # CRIAR JSON
    # =====================================================

    if erros_niveis:
        sys.exit("ERRO - Níveis ATC não preservados:\n" + "\n".join(erros_niveis))

    temporario = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=os.path.dirname(os.path.abspath(SAIDA)),
            prefix=".medicamentos-", suffix=".tmp", delete=False
        ) as ficheiro:
            temporario = ficheiro.name
            json.dump(registos, ficheiro, ensure_ascii=False, indent=2)
            ficheiro.flush()
            os.fsync(ficheiro.fileno())
        os.replace(temporario, SAIDA)
        temporario = None
    finally:
        if temporario is not None and os.path.exists(temporario):
            os.unlink(temporario)


    # =====================================================
    # ESTATÍSTICAS
    # =====================================================

    total_farmacodinamica = sum(
        1
        for registo in registos
        if registo.get("video_farmacodinamica")
    )


    total_farmacocinetica = sum(
        1
        for registo in registos
        if registo.get("video_farmacocinetica")
    )


    total_indicacoes_resumidas = sum(
        1
        for registo in registos
        if registo.get("indicacao_resumida")
    )


    total_idades = sum(
        1
        for registo in registos
        if registo.get("idade_minima")
    )


    total_composicoes = sum(
        1
        for registo in registos
        if registo.get("composicao")
    )


    total_descricoes_forma = sum(
        1
        for registo in registos
        if registo.get("descricao_forma_farmaceutica")
    )


    print()

    print(
        f"SUCESSO: {len(registos)} medicamentos "
        f"convertidos para '{SAIDA}'."
    )

    print()

    print(
        f"Vídeos de farmacodinâmica: "
        f"{total_farmacodinamica}"
    )

    print(
        f"Vídeos de farmacocinética: "
        f"{total_farmacocinetica}"
    )

    print(
        f"Indicações resumidas: "
        f"{total_indicacoes_resumidas}"
    )

    print(
        f"Medicamentos com idade mínima: "
        f"{total_idades}"
    )

    print(
        f"Idades mínimas 'Não Disponível': "
        f"{idades_nao_disponiveis}"
    )

    print(
        f"Medicamentos com composição: "
        f"{total_composicoes}"
    )

    print(
        f"Medicamentos com descrição da forma farmacêutica: "
        f"{total_descricoes_forma}"
    )


    if avisos:

        print()
        print(f"{len(avisos)} aviso(s):")

        for aviso in avisos:
            print(" -", aviso)

    else:

        print()
        print(
            "Conversão concluída sem avisos."
        )


if __name__ == "__main__":
    converter()
