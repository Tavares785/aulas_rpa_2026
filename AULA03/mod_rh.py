"""Funcoes para cadastro e exibicao de colaboradores."""


def cadastrar_colaborador(nome: str, cargo: str, salario: float) -> dict:
    """Cria e retorna o registro estruturado de um colaborador."""
    return {
        "nome": nome,
        "cargo": cargo,
        "salario": salario,
    }


def exibir_colaboradores(lista_colaboradores: list) -> None:
    """Imprime os colaboradores presentes na lista."""
    if not lista_colaboradores:
        print("Nenhum colaborador cadastrado.")
        return

    for colaborador in lista_colaboradores:
        print(
            f"Nome: {colaborador['nome']} | "
            f"Cargo: {colaborador['cargo']} | "
            f"Salario: R$ {colaborador['salario']:.2f}"
        )