CONFIRMACIONES = {
    "obtener_estado_pc": False,
    "abrir_programa": False,
    "abrir_pagina_web": False,
}


def requiere_confirmacion(nombre):
    if nombre not in CONFIRMACIONES:
        raise ValueError(
            f"No existe una política de permisos para: {nombre}"
        )

    return CONFIRMACIONES[nombre]


def solicitar_confirmacion(descripcion):
    print(f"\nAlfred solicita autorización para: {descripcion}")

    respuesta = input(
        "Escribe CONFIRMAR para autorizar la acción: "
    )

    return respuesta.strip() == "CONFIRMAR"