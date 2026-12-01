"""Menu principal do cadastro de colaboradores."""

from mod_rh import cadastrar_colaborador, exibir_colaboradores


def main() -> None:
    """Executa o menu interativo de cadastro de colaboradores."""
    lista_colaboradores = []

    while True:
        print("\n1 - Cadastrar")
        print("2 - Listar")
        print("0 - Sair")
        opcao = input("Escolha uma opcao: ").strip()

        if opcao == "1":
            nome = input("Nome: ").strip()
            cargo = input("Cargo: ").strip()
            salario = float(input("Salario: ").strip())
            colaborador = cadastrar_colaborador(nome, cargo, salario)
            lista_colaboradores.append(colaborador)
            print("Colaborador cadastrado com sucesso.")
        elif opcao == "2":
            exibir_colaboradores(lista_colaboradores)
        elif opcao == "0":
            print("Programa encerrado.")
            break
        else:
            print("Opcao invalida.")


if __name__ == "__main__":
    main()