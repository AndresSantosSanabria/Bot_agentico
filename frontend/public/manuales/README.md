# Manuales de usuario (.pptx)

Este directorio alimenta la **guía IA** del chat: `ai_provider._manual_context`
extrae los párrafos de cada presentación y los usa como referencia cuando el
nodo de error tiene un `manual_url` que empieza por `/manuales/`.

## Ficheros esperados

| Fichero | Sistema |
|---------|---------|
| `manual-segundo-factor.pptx` | Keycloak · segundo factor |
| `manual-firma-personal.pptx` | Keycloak · firma personal |
| `manual-proyecta-rol-director.pptx` | Proyecta · rol director |

## Comportamiento si faltan

- El directorio no existe → el backend avisa en el arranque
  (`directorio de manuales ausente: ...`) y la guía funciona **sin extractos**.
- Falta un fichero concreto → warning en el intento y respuesta del modelo
  limitada al texto del nodo (nunca lanza error al usuario).

Coloca aquí los `.pptx` y vuelve a construir: Vite copia `public/` a `dist/`,
y el contenedor los sirve en `/manuales/*.pptx`.
