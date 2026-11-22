from alfred.agent import AlfredAgent
import logging

from alfred.logging_config import configurar_logging


def main():
    configurar_logging()
    logging.getLogger("alfred").info("Alfred iniciado")
    
    alfred = AlfredAgent()

    message = input("Tú: ")
    response = alfred.process_message(message)

    print(f"{alfred.name}: {response}")


if __name__ == "__main__":
    main()