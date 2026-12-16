# Base documental del bot

Coloca aquí documentos `PDF`, `DOCX`, `TXT` o `MD`, o cárgalos desde `POST /api/v1/admin/documentos` con un administrador.

El bot no hace fine-tuning: divide el texto en fragmentos, crea embeddings y los guarda en PostgreSQL/pgvector. Cuando el árbol de soporte no resuelve una pregunta, el agente consulta esos fragmentos y responde sólo con la evidencia recuperada.

La base es cerrada: si no encuentra evidencia suficiente aquí, el bot pide más contexto o propone escalar el caso; nunca consulta internet.

No guardes contraseñas, códigos MFA, datos personales ni información que no deba aparecer en las respuestas del chat.
