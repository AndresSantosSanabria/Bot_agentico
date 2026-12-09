-- =====================================================================
-- Mesa de Ayuda Híbrida · Esquema PostgreSQL + pgvector
-- Se ejecuta automaticamente en el primer arranque de docker-compose
-- (montado en /docker-entrypoint-initdb.d/00_schema.sql).
-- El usuario administrador del panel NO se siembra aqui: se crea en el
-- primer arranque de la aplicacion con bcrypt (ver backend/app/main.py).
-- =====================================================================

CREATE EXTENSION IF NOT EXISTS vector;

-- ---------------------------------------------------------------------
-- Usuarios del panel de control (RBAC: admin / editor / viewer)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS usuarios_panel (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    username            TEXT NOT NULL UNIQUE,
    password_hash       TEXT NOT NULL,
    nombre              TEXT NOT NULL DEFAULT '',
    rol                 TEXT NOT NULL DEFAULT 'viewer'
                        CHECK (rol IN ('admin', 'editor', 'viewer')),
    sistemas_permitidos TEXT[] NOT NULL DEFAULT '{}',
    activo              BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- Nodos del arbol determinista (respuestas quemadas, Nivel 0)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS nodos_flujo (
    id               TEXT PRIMARY KEY,
    sistema          TEXT NOT NULL,
    titulo           TEXT NOT NULL,
    respuesta_texto  TEXT NOT NULL,
    manual_url       TEXT,
    palabras_clave   TEXT[] NOT NULL DEFAULT '{}',
    requiere_agente  BOOLEAN NOT NULL DEFAULT FALSE,
    es_clarificacion BOOLEAN NOT NULL DEFAULT FALSE,
    botones          JSONB NOT NULL DEFAULT '[]',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_nodos_sistema ON nodos_flujo (sistema);

-- ---------------------------------------------------------------------
-- Frases ancla (utterances) con embeddings en pgvector (indice HNSW)
-- embedding es NULL hasta que se vectoriza (auto-vectorizacion inicial
-- en el arranque o desde el panel con "Sincronizar embeddings").
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS intenciones_ancla (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    texto            TEXT NOT NULL,
    sistema          TEXT,
    tipo_intencion   TEXT NOT NULL
                     CHECK (tipo_intencion IN
                            ('duda_operativa', 'error_bloqueo',
                             'solicitud_accion', 'ambiguo')),
    nodo_destino_id  TEXT NOT NULL REFERENCES nodos_flujo (id)
                     ON DELETE CASCADE,
    embedding        vector(1536),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_intenciones_sistema ON intenciones_ancla (sistema);
CREATE INDEX IF NOT EXISTS idx_intenciones_nodo    ON intenciones_ancla (nodo_destino_id);
CREATE INDEX IF NOT EXISTS idx_intenciones_hnsw    ON intenciones_ancla
        USING hnsw (embedding vector_cosine_ops);

-- Configuración editable de IA (la clave se guarda cifrada por la aplicación).
CREATE TABLE IF NOT EXISTS configuracion_ia (
    id SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    api_key_cifrada TEXT NOT NULL DEFAULT '',
    usar_clave_entorno BOOLEAN NOT NULL DEFAULT TRUE,
    base_url TEXT NOT NULL DEFAULT '',
    embedding_model TEXT NOT NULL DEFAULT 'text-embedding-3-small',
    intent_model TEXT NOT NULL DEFAULT 'gpt-4o-mini',
    guide_model TEXT NOT NULL DEFAULT 'gpt-4o-mini',
    guia_diagnostico BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO configuracion_ia (id) VALUES (1) ON CONFLICT (id) DO NOTHING;

-- ======================================================================
-- DATOS SEMILLA
-- ======================================================================

-- ---------------------------- KEYCLOAK -------------------------------
INSERT INTO nodos_flujo
    (id, sistema, titulo, respuesta_texto, manual_url, palabras_clave,
     requiere_agente, es_clarificacion, botones)
VALUES
('keycloak_bienvenida', 'keycloak', 'Soporte de Keycloak',
 'Hola, soy el asistente de la Mesa de Ayuda para Keycloak. Puedo ayudarte con el acceso, la contrasena, el error 403, el segundo factor con codigo QR (primer ingreso, codigo invalido, bloqueos y cambio de celular) y la activacion de tu firma electronica personal. Selecciona una opcion o escribe lo que necesitas.',
 'https://docs.example.org/keycloak/manual-usuario.pdf',
 ARRAY['hola', 'ayuda', 'inicio'], false, false,
 '[{"label":"Ver opciones","next_node_id":"keycloak_menu"},
   {"label":"No puedo iniciar sesion","next_node_id":"keycloak_login"},
   {"label":"Segundo factor (QR)","next_node_id":"keycloak_2fa_menu"},
   {"label":"Firma personal","next_node_id":"keycloak_firma_menu"}]'),

('keycloak_menu', 'keycloak', 'Opciones de soporte Keycloak',
 'Estas son las gestiones que puedo resolver de inmediato para Keycloak:',
 'https://docs.example.org/keycloak/manual-usuario.pdf',
 ARRAY['menu', 'opciones'], false, false,
 '[{"label":"Recuperar contrasena","next_node_id":"keycloak_password"},
   {"label":"Error al iniciar sesion","next_node_id":"keycloak_login"},
   {"label":"Error 403 / acceso denegado","next_node_id":"keycloak_403"},
   {"label":"Reseteo de 2FA","next_node_id":"keycloak_2fa"},
   {"label":"Segundo factor (QR): primer ingreso y problemas","next_node_id":"keycloak_2fa_menu"},
   {"label":"Firma personal: activar y verificar","next_node_id":"keycloak_firma_menu"},
   {"label":"Consola de cuenta","next_node_id":"keycloak_cuenta"}]'),

('keycloak_login', 'keycloak', 'No puedo iniciar sesion en Keycloak',
 'Pasos para recuperar el acceso: 1) Verifica que tu usuario pertenezca al realm correcto. 2) Confirma que la contrasena no este bloqueada por intentos fallidos. 3) Usa la opcion de recuperacion de contrasena. Si el bloqueo persiste, el equipo debe desbloquear tu cuenta desde el administrador de usuarios.',
 'https://docs.example.org/keycloak/manual-usuario.pdf#acceso',
 ARRAY['no puedo entrar', 'error de login', 'login fallido'], false, false,
 '[{"label":"Recuperar contrasena","next_node_id":"keycloak_password"},
   {"label":"Volver al menu","next_node_id":"keycloak_menu"}]'),

('keycloak_password', 'keycloak', 'Recuperar o resetear la contrasena',
 'Para resetear tu contrasena en Keycloak: 1) Entra a la pagina de login y pulsa "Olvide mi contrasena". 2) Ingresa tu correo institucional y espera el codigo de verificacion. 3) Define una contrasena nueva de al menos 12 caracteres. El cambio se refleja en menos de 5 minutos.',
 'https://docs.example.org/keycloak/manual-usuario.pdf#contrasena',
 ARRAY['recuperar clave', 'olvide mi clave', 'resetear contrasena', 'cambiar contrasena'],
 false, false,
 '[{"label":"Volver al menu","next_node_id":"keycloak_menu"},
   {"label":"Necesito resetear 2FA","next_node_id":"keycloak_2fa"}]'),

('keycloak_403', 'keycloak', 'Error 403 / acceso denegado',
 'El error 403 significa que tu sesion es valida pero no tienes el rol requerido para el recurso. Solucion: 1) Cierra sesion completa y vuelve a entrar para refrescar los roles. 2) Verifica que estes en el realm y client correctos. 3) Si persiste, solicita la asignacion del rol al administrador del sistema.',
 'https://docs.example.org/keycloak/manual-usuario.pdf#error-403',
 ARRAY['error 403', '403', 'acceso denegado', 'access denied'], false, false,
 '[{"label":"Volver al menu","next_node_id":"keycloak_menu"},
   {"label":"Revisar inicio de sesion","next_node_id":"keycloak_login"}]'),

('keycloak_2fa', 'keycloak', 'Cambio o perdida de celular: restablecer el segundo factor',
 'Rama A - Cambio de celular: si transfirio sus cuentas al celular nuevo y sus codigos siguen funcionando, NO necesita realizar ningun procedimiento. Rama B - Si no puede generar los codigos, restablezca el segundo factor en 4 pasos: 1) Solicite el restablecimiento: abra un ticket en Aranda (o pida a la mesa de ayuda que lo abra) especificando si es cambio de celular o perdida/robo. 2) Verifique su identidad: la mesa de ayuda hara una videollamada por Teams; si no puede, presientese en la mesa con su cedula. 3) Espere la confirmacion: un administrador eliminara UNICAMENTE el registro anterior; su usuario, su firma y sus documentos NO cambian. 4) Registre nuevamente el celular: en el siguiente ingreso aparecera un nuevo codigo QR y debera escanearlo con su aplicacion autenticadora. Recuerde que tras el restablecimiento su firma electronica y sus documentos quedan intactos.',
 '/manuales/manual-segundo-factor.pptx',
 ARRAY['2fa', 'restablecer 2fa', 'resetear 2fa', 'cambie de celular', 'perdi mi celular',
       'me robaron el celular', 'celular nuevo'],
 true, false,
 '[{"label":"Primer ingreso: registrar celular","next_node_id":"keycloak_2fa_primer_ingreso"},
   {"label":"Menu de segundo factor","next_node_id":"keycloak_2fa_menu"},
   {"label":"Firma personal","next_node_id":"keycloak_firma_menu"}]'),

('keycloak_cuenta', 'keycloak', 'Consola de cuenta de Keycloak',
 'Tu consola de cuenta esta disponible en la URL del portal: alli puedes editar tu nombre, correo, idioma y contrasena sin intervencion del administrador. Recuerda iniciar sesion primero con tu usuario institucional.',
 'https://docs.example.org/keycloak/manual-usuario.pdf#cuenta',
 ARRAY['cuenta', 'consola de cuenta', 'mi cuenta'], false, false,
 '[{"label":"Volver al menu","next_node_id":"keycloak_menu"}]'),

('clarificacion_keycloak', 'keycloak', 'No estoy seguro de lo que necesitas',
 'No logre identificar tu necesidad con precision. Elige una de estas opciones de Keycloak y continuamos:',
 'https://docs.example.org/keycloak/manual-usuario.pdf',
 ARRAY[]::text[], false, true,
 '[{"label":"Menu de Keycloak","next_node_id":"keycloak_menu"},
   {"label":"No puedo iniciar sesion","next_node_id":"keycloak_login"},
   {"label":"Segundo factor (QR)","next_node_id":"keycloak_2fa_menu"},
   {"label":"Firma personal","next_node_id":"keycloak_firma_menu"},
   {"label":"Recuperar contrasena","next_node_id":"keycloak_password"}]'),

-- --------------------------- SUPERVISA -------------------------------
('supervisa_bienvenida', 'supervisa', 'Soporte de Supervisa',
 'Hola, soy el asistente de la Mesa de Ayuda para Supervisa. Puedo ayudarte con el acceso, la recuperacion de acceso y la creacion de tickets. Selecciona una opcion o escribe lo que necesitas.',
 'https://docs.example.org/supervisa/manual-usuario.pdf',
 ARRAY['buenas', 'inicio'], false, false,
 '[{"label":"Ver opciones","next_node_id":"supervisa_menu"},
   {"label":"No puedo entrar a Supervisa","next_node_id":"supervisa_login"}]'),

('supervisa_menu', 'supervisa', 'Opciones de soporte Supervisa',
 'Estas son las gestiones que puedo resolver de inmediato para Supervisa:',
 'https://docs.example.org/supervisa/manual-usuario.pdf',
 ARRAY['menu supervisa', 'opciones supervisa'], false, false,
 '[{"label":"No puedo entrar","next_node_id":"supervisa_login"},
   {"label":"Recuperar acceso","next_node_id":"supervisa_clave"},
   {"label":"Crear ticket","next_node_id":"supervisa_ticket"}]'),

('supervisa_login', 'supervisa', 'Revisemos tu acceso a Supervisa',
 'Para identificar la causa, ¿que mensaje o codigo de error aparece en pantalla? Por ejemplo: usuario o contrasena incorrectos, cuenta bloqueada, acceso denegado/403 o una pagina que no carga. Mientras me confirmas, revisa que estes usando tu cuenta institucional. Si indica contrasena incorrecta, usa la opcion de recuperacion; si indica cuenta bloqueada, solicita el desbloqueo a soporte; si aparece 403, pide que revisen tus permisos; si la pagina no carga, prueba en una ventana privada. Copia aqui el texto exacto del error (sin compartir tu contrasena) y te indico el paso adecuado.',
 'https://docs.example.org/supervisa/manual-usuario.pdf#acceso',
 ARRAY['supervisa no entra', 'no puedo entrar a supervisa', 'supervisa caido', 'no me puedo loguear en supervisa', 'no puedo iniciar sesion en supervisa'],
 false, false,
 '[{"label":"Recuperar acceso","next_node_id":"supervisa_clave"},
   {"label":"Volver al menu","next_node_id":"supervisa_menu"}]'),

('supervisa_clave', 'supervisa', 'Recuperar el acceso a Supervisa',
 'Para recuperar tu acceso: 1) Pulsa "No recuerdo mi contrasena" en la pantalla de login de Supervisa. 2) Ingresa tu correo institucional. 3) Sigue el enlace que recibas (caduca en 30 minutos). 4) Define una contrasena nueva y vuelve a entrar.',
 'https://docs.example.org/supervisa/manual-usuario.pdf#recuperar',
 ARRAY['olvide mi clave de supervisa', 'recuperar acceso', 'no recuerdo mi clave'],
 false, false,
 '[{"label":"Volver al menu","next_node_id":"supervisa_menu"},
   {"label":"Crear un ticket","next_node_id":"supervisa_ticket"}]'),

('supervisa_ticket', 'supervisa', 'Creacion de ticket en Supervisa',
 'Puedo escalar tu caso a un agente para que el ticket se registre en Supervisa con la prioridad correspondiente. Cuando lo solicites, confirma el titulo breve del incidente y el impacto estimado; el agente creara el ticket y te devolvera el numero de seguimiento.',
 'https://docs.example.org/supervisa/manual-usuario.pdf#tickets',
 ARRAY['ticket', 'crear ticket', 'reportar incidente', 'necesito un ticket'],
 true, false,
 '[{"label":"Volver al menu","next_node_id":"supervisa_menu"},
   {"label":"Problema de acceso","next_node_id":"supervisa_login"}]'),

('clarificacion_supervisa', 'supervisa', 'No estoy seguro de lo que necesitas',
 'No logre identificar tu necesidad con precision. Elige una de estas opciones de Supervisa y continuamos:',
 'https://docs.example.org/supervisa/manual-usuario.pdf',
 ARRAY[]::text[], false, true,
 '[{"label":"Menu de Supervisa","next_node_id":"supervisa_menu"},
   {"label":"No puedo entrar","next_node_id":"supervisa_login"},
   {"label":"Recuperar acceso","next_node_id":"supervisa_clave"}]'),

-- -------------------------- GLOBAL -----------------------------------
('bienvenida_global', 'global', '¡Hola, un gusto saludarte! Soy Andy',
 '¿Como te puedo ayudar el dia de hoy? Puedo orientarte con dudas, inquietudes o sobre el uso de las aplicaciones de la Secretaria de Transformacion Digital. Cuentame que necesitas con tus propias palabras y buscare la mejor forma de ayudarte.',
 NULL,
 ARRAY['hola', 'buenas', 'ayuda', 'inicio', 'menu general', 'aplicaciones'],
 false, false,
 '[]'),

('clarificacion_global', 'global', 'Cuéntame un poco más',
 'Quiero ayudarte. ¿Me cuentas un poco más sobre lo que intentas hacer, qué aplicación estabas usando o qué mensaje te aparece?',
 NULL,
 ARRAY[]::text[], false, true,
 '[]')
ON CONFLICT (id) DO NOTHING;

-- ======================================================================
-- NUEVOS FLUJOS POR MANUAL
--   1. Proyecta (rol director)  -> sistema nuevo "proyecta"
--   2. Segundo factor con QR    -> nodos bajo "keycloak"
--   3. Firma personal           -> nodos bajo "keycloak"
-- Cada nodo explica el procedimiento paso a paso y enlaza su manual
-- .pptx servido por el contenedor en /manuales/ (frontend/public/manuales).
-- ======================================================================
INSERT INTO nodos_flujo
    (id, sistema, titulo, respuesta_texto, manual_url, palabras_clave,
     requiere_agente, es_clarificacion, botones)
VALUES
-- --------------------------- PROYECTA -------------------------------
('proyecta_bienvenida', 'proyecta', 'Soporte de Proyecta',
 'Hola, soy el asistente de la Mesa de Ayuda para Proyecta, la plataforma de gestion de proyectos de la Secretaria para el rol director. Puedo guiarte en el Dashboard (proyectos hechos, total de proyectos, avance promedio, entregables atrasados y proximos a vencer), en el modulo Proyectos con sus filtros, en las notificaciones, en la carga de documentos del proyecto, en los 7 modulos de informacion, en el avance con el diagrama de Gantt, en la matriz de riesgos y en las evidencias. Selecciona una opcion o escribe lo que necesitas.',
 '/manuales/manual-proyecta-rol-director.pptx',
 ARRAY['hola proyecta', 'buenas proyecta', 'proyecta'], false, false,
 '[{"label":"Ver opciones","next_node_id":"proyecta_menu"},
   {"label":"Dashboard","next_node_id":"proyecta_dashboard"},
   {"label":"Proyectos","next_node_id":"proyecta_proyectos"}]'),

('proyecta_menu', 'proyecta', 'Opciones de soporte Proyecta',
 'Estas son las secciones del manual de Proyecta (rol director) que puedo explicarte paso a paso:',
 '/manuales/manual-proyecta-rol-director.pptx',
 ARRAY['menu proyecta', 'opciones proyecta', 'ayuda proyecta'], false, false,
 '[{"label":"Dashboard (indicadores)","next_node_id":"proyecta_dashboard"},
   {"label":"Proyectos asignados","next_node_id":"proyecta_proyectos"},
   {"label":"Filtros (PETI, estado, dependencia)","next_node_id":"proyecta_filtros"},
   {"label":"Notificaciones","next_node_id":"proyecta_notificaciones"},
   {"label":"Documentos y estados","next_node_id":"proyecta_documentos"},
   {"label":"Informacion del proyecto (7 modulos)","next_node_id":"proyecta_informacion"},
   {"label":"Avance y Gantt","next_node_id":"proyecta_avance"},
   {"label":"Matriz de riesgos","next_node_id":"proyecta_riesgos"},
   {"label":"Evidencias","next_node_id":"proyecta_evidencias"}]'),

('proyecta_proyectos', 'proyecta', 'Modulo Proyectos: proyectos asignados',
 'Como funciona el modulo Proyectos (manual del rol director): 1) Cuando el gestor crea un proyecto, este aparece en la seccion "Proyectos" con los proyectos asignados al director correspondiente, y llega una notificacion de creacion del nuevo proyecto. 2) Cada fila muestra: Acciones con el boton "Abrir" (carga documentacion adicional), Codigo (identifica el proyecto de forma practica), Nombre del proyecto (puesto por el gestor), Dependencia (secretaria a la que va dirigido), Director (elegido por el gestor), PETI (Planificacion Estrategica de Tecnologias de la Informacion), Avance (que tan avanzado va el proyecto) y Estado (proceso actual del proyecto). 3) Use el boton "Abrir" para subir los documentos que el proyecto requiera. 4) Puede personalizar la vista de la lista. Recomendacion: revise primero Avance y Estado de cada fila para priorizar su seguimiento.',
 '/manuales/manual-proyecta-rol-director.pptx',
 ARRAY['proyectos asignados', 'ver proyectos', 'buscar proyectos', 'abrir proyecto', 'columnas de proyectos'],
 false, false,
 '[{"label":"Filtros de busqueda","next_node_id":"proyecta_filtros"},
   {"label":"Cargar documentos","next_node_id":"proyecta_documentos"},
   {"label":"Notificaciones","next_node_id":"proyecta_notificaciones"},
   {"label":"Menu de Proyecta","next_node_id":"proyecta_menu"}]'),

('proyecta_dashboard', 'proyecta', 'Dashboard de Proyecta (rol director)',
 'El modulo Dashboard permite al rol director visualizar 5 indicadores: 1) Proyectos hechos: los proyectos ya ejecutados. 2) Total de proyectos: el conteo general. 3) Avance promedio: el porcentaje consolidado de avance. 4) Entregables atrasados: entregables cuya fecha ya vencio. 5) Proximos a vencer: entregables con fecha limite cercana. Como usarlo: 1) Ingrese a Proyecta con su cuenta. 2) Abra el modulo Dashboard desde la pagina principal. 3) Revise los 5 indicadores en pantalla. 4) Seleccione un proyecto para abrir su ficha y ver el detalle. Recomendacion: revise primero "entregables atrasados" y "proximos a vencer" para priorizar el seguimiento de su area.',
 '/manuales/manual-proyecta-rol-director.pptx',
 ARRAY['dashboard', 'panel de proyecta', 'entregables atrasados', 'avance promedio', 'proximos a vencer'],
 false, false,
 '[{"label":"Proyectos asignados","next_node_id":"proyecta_proyectos"},
   {"label":"Menu de Proyecta","next_node_id":"proyecta_menu"}]'),

('proyecta_notificaciones', 'proyecta', 'Notificaciones del director',
 'El modulo Proyecta muestra una notificacion visual con los nuevos mensajes del rol director (por ejemplo la creacion de un nuevo proyecto). Para buscar rapidamente sin leer todas las que ya estan leidas, existen 5 filtros: 1) Todas, 2) Recordatorios, 3) Aprobaciones, 4) Observaciones, 5) Envios. Ademas, los estados le muestran las notificaciones que desea ver: "No leidas", "Todas" o "Leidas". Procedimiento: 1) Abra el panel de notificaciones. 2) Seleccione el filtro deseado (por ejemplo Aprobaciones). 3) Cambie el estado a "No leidas" para ver solo lo nuevo. 4) Abra el mensaje para accionarlo. Recomendacion: revise primero "No leidas" con el filtro Aprobaciones para no dejar aprobaciones pendientes.',
 '/manuales/manual-proyecta-rol-director.pptx',
 ARRAY['notificaciones', 'no leidas', 'recordatorios', 'aprobaciones', 'observaciones'],
 false, false,
 '[{"label":"Proyectos asignados","next_node_id":"proyecta_proyectos"},
   {"label":"Menu de Proyecta","next_node_id":"proyecta_menu"}]'),

('proyecta_filtros', 'proyecta', 'Filtros de busqueda del modulo Proyectos',
 'El modulo Proyectos permite filtrar los proyectos que el gestor asigne. Filtros disponibles: 1) PETI: filtra las estrategias TI segun cuenten o no con la Planificacion Estrategica de Tecnologias de la Informacion. 2) Estado: permite filtrar la lista de registros segun su situacion actual en la plataforma. 3) Dependencia: filtra por la secretaria responsable. La seleccion de filtros permite al rol director agrupar los proyectos asignados aplicando los criterios de busqueda segun tres parametros: dependencia, PETI y estado. Procedimiento: 1) Entre al modulo Proyectos. 2) Seleccione el criterio (dependencia, PETI o estado). 3) Elija el valor buscado. 4) La lista se actualiza con los proyectos que cumplen el criterio. 5) Limpie el criterio para volver al listado completo.',
 '/manuales/manual-proyecta-rol-director.pptx',
 ARRAY['filtros', 'filtrar proyectos', 'filtro de busqueda', 'filtrar por estado', 'filtrar por peti'],
 false, false,
 '[{"label":"Proyectos asignados","next_node_id":"proyecta_proyectos"},
   {"label":"Menu de Proyecta","next_node_id":"proyecta_menu"}]'),

('proyecta_documentos', 'proyecta', 'Carga y estados de documentos del proyecto',
 'Flujo completo de documentos: 1) Presione "Abrir" en el proyecto TIC para subir la documentacion adicional que el proyecto requiere: Documento de viabilidad, Plan de Comunicaciones y Matriz de Riesgos de Viabilidad. 2) Cuando se carguen los documentos se activa el boton "Cargar documentos" (los documentos son fundamentales para el proyecto); oprimalo y la plataforma lo devolvera a la pantalla principal. 3) Al abrir el proyecto vera los tres documentos con su estado y dos opciones en cada uno: "Ver" (visor de PDF para verlo en linea) y "Descargar" (lo guarda en su computador). El Estado lo da el gestor: "Pendiente" o "Verificado". 4) Estados que vera: "Docs. Pendientes Verificacion" = el gestor aun no revisa los enviados; presione "Abrir" para saber cuantos archivos llevan verificados y, cuando esten todos, el gestor confirma la validacion. "Docs. Devueltos" = el gestor encontro irregularidades: haga clic en la flecha para continuar, presione "Abrir" y vera el documento con el letrero "devuelto" y, en la parte inferior del bloque de carga, lo que falto segun el gestor; vuelva a subir el archivo corregido. 5) Una vez verificados los documentos, la plataforma pedira mas informacion del proyecto en los 7 modulos (siguiente opcion).',
 '/manuales/manual-proyecta-rol-director.pptx',
 ARRAY['subir documentos', 'cargar documentos', 'docs devueltos', 'documentos devueltos',
       'pendiente de verificacion', 'verificacion de documentos'],
 false, false,
 '[{"label":"Informacion del proyecto","next_node_id":"proyecta_informacion"},
   {"label":"Proyectos asignados","next_node_id":"proyecta_proyectos"},
   {"label":"Menu de Proyecta","next_node_id":"proyecta_menu"}]'),

('clarificacion_proyecta', 'proyecta', 'No identifique que necesitas en Proyecta',
 'No logre identificar tu necesidad con precision dentro de Proyecta. Elige una de estas secciones y te guio paso a paso:',
 '/manuales/manual-proyecta-rol-director.pptx',
 ARRAY[]::text[], false, true,
 '[{"label":"Menu de Proyecta","next_node_id":"proyecta_menu"},
   {"label":"Dashboard","next_node_id":"proyecta_dashboard"},
   {"label":"Proyectos asignados","next_node_id":"proyecta_proyectos"},
   {"label":"Documentos del proyecto","next_node_id":"proyecta_documentos"}]'),

('proyecta_informacion', 'proyecta', 'Informacion del proyecto: los 7 modulos',
 'Una vez verificados los documentos, complete la informacion del proyecto en 7 modulos. El asistente obligatorio completitivo le muestra en que parte del proceso se ubica; en la cabecera vera el Codigo, el Nombre del proyecto, el director asignado y un objetivo registrado (el Nombre y el Objetivo se pueden editar). Modulo 1 - Documentos del proyecto: adjunte en formato PDF el Acta de constitucion y el Cronograma del proyecto. Modulo 2 - Datos complementarios: dependencia y/o secretaria responsable (presione el campo, busque y seleccione), fecha de registro (la carga el sistema automaticamente, no se puede editar), presupuesto aproximado, alcance y objetivos especificos (ilimitados). Modulo 3 - Patrocinador del proyecto: nombre, cargo, proceso SIGC y procedimiento; Equipo de trabajo: nombre, cargo, rol en el proyecto, dependencia, telefono y correo por integrante; Grupo de intereses (stakeholders): rol, descripcion, interes/expectativas e impacto en el proyecto. Modulo 4 - Fases, hitos y entregables: minimo uno de cada uno; si son varios, cada grupo debe sumar 100%. Modulo 5 - PETI: marque si el proyecto es Plan Estrategico de Tecnologia de Informacion; si marca "no" puede seguir con los siguientes modulos. Modulo 6 - Preguntas de cumplimiento: responda si, no o no aplica. Modulo 7 - Riesgos: describa brevemente los riesgos que impactan la operacion en general y las amenazas detectadas en el ambito de seguridad.',
 '/manuales/manual-proyecta-rol-director.pptx',
 ARRAY['informacion del proyecto', '7 modulos', 'siete modulos', 'datos complementarios',
       'patrocinador', 'fases hitos y entregables', 'acta de constitucion'],
 false, false,
 '[{"label":"Documentos del proyecto","next_node_id":"proyecta_documentos"},
   {"label":"Avance y Gantt","next_node_id":"proyecta_avance"},
   {"label":"Menu de Proyecta","next_node_id":"proyecta_menu"}]'),

('proyecta_avance', 'proyecta', 'Avance del proyecto y diagrama de Gantt',
 'Cuando se completa la informacion del proyecto puede ver el resumen del proyecto actual en "Avance del proyecto". El modulo Diagrama de Gantt permite ver de manera visual el cronograma del proyecto y el estado de las tareas. Si presiona "ver detalles" se despliega mas informacion: permite identificar que tareas estan a vencer y cuales ya estan entregadas, e indica el significado de los colores o indicadores de la barra. Procedimiento: 1) Abra el proyecto desde el modulo Proyectos. 2) Entre a "Avance del proyecto" y revise el resumen. 3) Abra el diagrama de Gantt. 4) Pulse "ver detalles" para leer tareas, colores y vencimientos.',
 '/manuales/manual-proyecta-rol-director.pptx',
 ARRAY['avance del proyecto', 'diagrama de gantt', 'gantt', 'cronograma'], false, false,
 '[{"label":"Matriz de riesgos","next_node_id":"proyecta_riesgos"},
   {"label":"Evidencias","next_node_id":"proyecta_evidencias"},
   {"label":"Menu de Proyecta","next_node_id":"proyecta_menu"}]'),

('proyecta_riesgos', 'proyecta', 'Matriz de riesgos del proyecto',
 'Acciones disponibles en la matriz de riesgos: 1) "Agregar riesgo": anade nuevos riesgos a la matriz; al hacerlo aparece una pantalla con Descripcion del riesgo (la condicion o el evento que puede causar riesgo en el proyecto), Tipo de riesgo (se escoge la clasificacion de la condicion), Como mitigar el riesgo (aceptar, mitigar, transferir o evitar) y Responsable (quien se encarga de arreglar aquel riesgo). 2) "Descargar excel": descarga una copia actualizada de la matriz de riesgos en Excel. 3) "Como leer la matriz": pequena guia de como se debe leer la matriz. 4) "Refrescar": actualiza el registro de riesgos. Recomendacion: pulse "Refrescar" antes de descargar el Excel para llevar la version mas reciente.',
 '/manuales/manual-proyecta-rol-director.pptx',
 ARRAY['matriz de riesgos', 'agregar riesgo', 'riesgos'], false, false,
 '[{"label":"Evidencias","next_node_id":"proyecta_evidencias"},
   {"label":"Avance y Gantt","next_node_id":"proyecta_avance"},
   {"label":"Menu de Proyecta","next_node_id":"proyecta_menu"}]'),

('proyecta_evidencias', 'proyecta', 'Evidencias del proyecto',
 'El modulo de Evidencias reune todos los documentos que tiene el proyecto: es un gestor de documentos rapido que permite acceder a los documentos cargados en el sistema sobre ese proyecto en especifico. Filtros rapidos: Todos, Documentos del Proyecto, Documentos Avanzados, Documentos Dinamicos, Evidencias de Entregables, Cronograma, Matriz de riesgos, Cambios de Fecha, Cambios de Descripcion, Acta de Cierre e Informe de Avance. Al abrir un documento se despliega una pantalla emergente con: el nombre del documento subido con el identificador del proyecto actual, la fecha especifica en que se subio, el usuario responsable del archivo, en que parte del proyecto se adjunto y el identificador actual del estado del archivo.',
 '/manuales/manual-proyecta-rol-director.pptx',
 ARRAY['evidencias', 'acta de cierre', 'informe de avance', 'documentos del proyecto'],
 false, false,
 '[{"label":"Documentos del proyecto","next_node_id":"proyecta_documentos"},
   {"label":"Menu de Proyecta","next_node_id":"proyecta_menu"}]'),

-- ------------------ KEYCLOAK · SEGUNDO FACTOR (QR) -------------------
('keycloak_2fa_menu', 'keycloak', 'Segundo factor de autenticacion con codigo QR',
 'Esta es la guia del segundo factor (codigo QR) para ingresar a las aplicaciones institucionales con tu cuenta de Keycloak, por ejemplo el Portal de firma personal. Para entrar necesitas tu usuario y contrasena institucionales y un codigo de 6 digitos que genera la aplicacion de tu celular; el codigo cambia cada 30 segundos y el QR se muestra una sola vez, solo para vincular el celular. Elige el tema que necesitas:',
 '/manuales/manual-segundo-factor.pptx',
 ARRAY['segundo factor', 'codigo qr', 'autenticador', 'doble factor', 'verificacion en dos pasos'],
 false, false,
 '[{"label":"Primer ingreso: registrar celular","next_node_id":"keycloak_2fa_primer_ingreso"},
   {"label":"Ingreso habitual con codigo","next_node_id":"keycloak_2fa_ingreso"},
   {"label":"El codigo no es valido","next_node_id":"keycloak_2fa_codigo_invalido"},
   {"label":"Ingreso bloqueado","next_node_id":"keycloak_2fa_bloqueo"},
   {"label":"No puedo escanear el QR","next_node_id":"keycloak_2fa_escanear"},
   {"label":"Cambio o perdida de celular","next_node_id":"keycloak_2fa"},
   {"label":"Cuidados de seguridad","next_node_id":"keycloak_2fa_seguridad"}]'),

('keycloak_2fa_primer_ingreso', 'keycloak', 'Primer ingreso: registra tu celular',
 'Guia exacta del primer ingreso (tarda aproximadamente 5 minutos): 1) Instale una aplicacion autenticadora en el celular: Microsoft Authenticator, Google Authenticator o FreeOTP (estan en Android y iOS). Si ya tiene una, no instale otra. 2) Entre a la aplicacion institucional, por ejemplo el Portal de firma personal, y oprima "Ingresar con mi cuenta institucional". 3) Escriba su usuario de dominio o correo institucional y su contrasena, y oprima Continuar. 4) El sistema mostrara un codigo QR: DEJE LA PAGINA ABIERTA y no la recargue, porque se genera un nuevo QR y el anterior deja de funcionar; si ya la recargo, elimine la cuenta agregada en la autenticadora y escanee el QR nuevo. 5) Abra la autenticadora: en Microsoft Authenticator oprima "+" y elija "Otra cuenta"; en Google Authenticator oprima "+" y "Escanear un codigo QR"; en FreeOTP oprima el icono de escaner superior. Escanee el QR. 6) Escriba en la pantalla el codigo de 6 digitos que muestra la app (caduca cada 30 segundos); el campo "Nombre del dispositivo" es opcional (ej. "Mi celular"). 7) Veras "Registro completado": oprima "Ingresar de nuevo con mi codigo" y repita usuario, contrasena y codigo para entrar. Nota: si ya tenia la aplicacion registrada y genera codigos correctamente, no la registre de nuevo.',
 '/manuales/manual-segundo-factor.pptx',
 ARRAY['primer ingreso', 'registrar celular', 'primera vez', 'qr'], false, false,
 '[{"label":"No puedo escanear el QR","next_node_id":"keycloak_2fa_escanear"},
   {"label":"El codigo no es valido","next_node_id":"keycloak_2fa_codigo_invalido"},
   {"label":"Menu de segundo factor","next_node_id":"keycloak_2fa_menu"}]'),

('keycloak_2fa_ingreso', 'keycloak', 'Ingresos siguientes con codigo de verificacion',
 'Una vez registrado el celular, cada ingreso sigue este flujo exacto: 1) Entre a la aplicacion institucional y oprima "Ingresar con mi cuenta institucional". 2) Escriba su usuario de dominio o correo institucional y su contrasena, y oprima Continuar. 3) Abra la aplicacion autenticadora en el celular y mire el codigo de la entrada "Gobernacion de Cundinamarca". 4) Escriba el codigo de verificacion de 6 digitos en la pantalla antes de que cambie (tiene 30 segundos). 5) Oprima "Verificar": si el codigo es correcto entra al sistema; si la aplicacion muestra varias entradas, use siempre la de "Gobernacion de Cundinamarca". Recomendacion: tenga el celular a la mano antes de empezar el login y escriba el codigo completo de una vez.',
 '/manuales/manual-segundo-factor.pptx',
 ARRAY['ingreso habitual', 'verificar codigo', 'codigo de verificacion', 'segunda vez'],
 false, false,
 '[{"label":"El codigo no es valido","next_node_id":"keycloak_2fa_codigo_invalido"},
   {"label":"Ingreso bloqueado","next_node_id":"keycloak_2fa_bloqueo"},
   {"label":"Menu de segundo factor","next_node_id":"keycloak_2fa_menu"}]'),

('keycloak_2fa_codigo_invalido', 'keycloak', 'El codigo de autenticacion no es valido',
 'Si el sistema rechaza su codigo de 6 digitos, verifique en este orden ANTES de pedir ayuda: 1) Fecha y hora del celular en modo automatico: en el celular entre a Ajustes, busque Fecha y hora y active la opcion automatica. Si la hora esta mal configurada el codigo es rechazada, y es la causa mas comun. 2) Espere a que la autenticadora genere un codigo nuevo. 3) Escribalo completo antes de que cambie (caduca cada 30 segundos). 4) Confirme que esta usando la entrada "Gobernacion de Cundinamarca" de su app y no otra cuenta agregada. 5) Oprima "Verificar" de nuevo. Si el problema continua, contacte la mesa de servicio con una captura de pantalla del mensaje de error y de la autenticadora, sin compartir nunca su codigo.',
 '/manuales/manual-segundo-factor.pptx',
 ARRAY['codigo invalido', 'codigo rechazado', 'no me acepta el codigo', 'el codigo no sirve'],
 false, false,
 '[{"label":"Ingreso bloqueado","next_node_id":"keycloak_2fa_bloqueo"},
   {"label":"Menu de segundo factor","next_node_id":"keycloak_2fa_menu"}]'),

('keycloak_2fa_bloqueo', 'keycloak', 'Ingreso bloqueado por muchos intentos',
 'Si el sistema bloqueo temporalmente su ingreso por varios intentos: 1) NO siga intentando: cada intento nuevo reinicia o prolonga el bloqueo. 2) Espere el tiempo que indique el mensaje de bloqueo temporal. 3) Revise la fecha y hora automatica de su celular y que este usando la entrada "Gobernacion de Cundinamarca". 4) Vuelva a intentar con su usuario y contrasena correctos y con el codigo vigente de la app. 5) Si el bloqueo persiste tras esperar, la mesa de servicio debe desbloquear su cuenta: tome una captura del mensaje para adjuntarla al ticket.',
 '/manuales/manual-segundo-factor.pptx',
 ARRAY['bloqueado', 'ingreso bloqueado', 'me bloquearon', 'intentos fallidos'],
 false, false,
 '[{"label":"El codigo no es valido","next_node_id":"keycloak_2fa_codigo_invalido"},
   {"label":"No puedo iniciar sesion","next_node_id":"keycloak_login"},
   {"label":"Menu de segundo factor","next_node_id":"keycloak_2fa_menu"}]'),

('keycloak_2fa_escanear', 'keycloak', 'No puedo escanear el codigo QR',
 'Si la camara no escanea el codigo QR, use la clave de configuracion con estos pasos: 1) En la pantalla del QR oprima el enlace "No consigues escanear?". 2) Seleccione "Agregar cuenta mediante una clave" (tambien llamada clave de configuracion). 3) En su aplicacion autenticadora elija agregar una cuenta manualmente con estos parametros EXACTOS: Tipo: basado en el tiempo; Algoritmo: SHA1; Digitos: 6; Intervalos: 30 segundos. 4) Copie la clave mostrada en pantalla, escribala en la app y guarde: la app empezara a generar codigos de 6 digitos. 5) Vuelva al login, escriba usuario, contrasena y el codigo vigente, y oprima Verificar. 6) Si el QR cambio porque recargo la pagina, elimine la cuenta agregada en la app y repita el proceso con el QR nuevo.',
 '/manuales/manual-segundo-factor.pptx',
 ARRAY['no puedo escanear', 'no escanea el qr', 'no consigo escanear', 'clave de configuracion'],
 false, false,
 '[{"label":"Primer ingreso","next_node_id":"keycloak_2fa_primer_ingreso"},
   {"label":"El codigo no es valido","next_node_id":"keycloak_2fa_codigo_invalido"},
   {"label":"Menu de segundo factor","next_node_id":"keycloak_2fa_menu"}]'),

('keycloak_2fa_seguridad', 'keycloak', 'Cuidados de seguridad del segundo factor',
 'Proteja su segundo factor: 1) No comparta el codigo QR ni la clave de configuracion: con cualquiera de los dos otra persona podria generar sus codigos de acceso. 2) Nunca comparta el codigo de 6 digitos, ni por telefono, chat o correo; el personal de soporte NUNCA debe solicitarlo, y si se lo piden, reportelo de inmediato. 3) No comparta su contrasena institucional. 4) Si perdio el celular, o cree que alguien vio su QR, clave de configuracion o contrasena, repartelo de inmediato a la mesa de servicio para que restablezcan su segundo factor.',
 '/manuales/manual-segundo-factor.pptx',
 ARRAY['comparti mi codigo', 'me robaron el codigo', 'seguridad', 'no debo compartir'],
 false, false,
 '[{"label":"Cambio o perdida de celular","next_node_id":"keycloak_2fa"},
   {"label":"Menu de segundo factor","next_node_id":"keycloak_2fa_menu"}]'),

-- ------------------ KEYCLOAK · FIRMA PERSONAL ------------------------
('keycloak_firma_menu', 'keycloak', 'Firma electronica personal',
 'Con tu cuenta institucional y tu segundo factor puedes habilitar tu firma electronica personal en el Portal de Firma Personal de la Gobernacion de Cundinamarca (https://saga.cundinamarca.gov.co/apps/firmaelectronica/portal/). La firma es un certificado emitido a tu nombre para firmar documentos PDF, se registra una sola vez y cada firma requiere iniciar sesion y aprobar el documento. Elige el tema que necesitas:',
 '/manuales/manual-firma-personal.pptx',
 ARRAY['firma personal', 'firma electronica', 'portal de firma'], false, false,
 '[{"label":"Que es mi firma","next_node_id":"keycloak_firma_que_es"},
   {"label":"Antes de empezar (requisitos)","next_node_id":"keycloak_firma_requisitos"},
   {"label":"Activar mi firma","next_node_id":"keycloak_firma_activar"},
   {"label":"Me aparece Un paso mas","next_node_id":"keycloak_firma_un_paso_mas"},
   {"label":"Declarar mi documento","next_node_id":"keycloak_firma_documento"},
   {"label":"Verificar mi firma","next_node_id":"keycloak_firma_verificar"},
   {"label":"Casos particulares","next_node_id":"keycloak_firma_casos"},
   {"label":"Preguntas frecuentes","next_node_id":"keycloak_firma_faq"}]'),

('keycloak_firma_que_es', 'keycloak', 'Que es su firma electronica personal',
 'Es un certificado emitido a su nombre por la Gobernacion de Cundinamarca que sirve para firmar documentos PDF en las aplicaciones institucionales habilitadas. Ideas clave: 1) Uso personal: el certificado es solo suyo y no se puede transferir; usted responde por las firmas hechas con su identidad. 2) Autenticacion: para cada firma debe iniciar sesion con su cuenta institucional y su segundo factor, y aprobar el documento. 3) Custodia: la entidad guarda sus llaves; usted no las recibe ni las saca del sistema. 4) Registro unico: se hace una sola vez, asi: leer las condiciones, aceptarlas y el portal emite su certificado y guarda la constancia.',
 '/manuales/manual-firma-personal.pptx',
 ARRAY['que es la firma', 'certificado electronico', 'como funciona la firma'],
 false, false,
 '[{"label":"Activar mi firma","next_node_id":"keycloak_firma_activar"},
   {"label":"Antes de empezar","next_node_id":"keycloak_firma_requisitos"},
   {"label":"Menu de firma","next_node_id":"keycloak_firma_menu"}]'),

('keycloak_firma_requisitos', 'keycloak', 'Antes de empezar: requisitos de la firma',
 'Tenga a la mano antes de entrar al portal: 1) Su cuenta institucional: usuario o correo institucional y contrasena. 2) Su celular con la aplicacion autenticadora: si es la primera vez que ingresa a una aplicacion institucional, registre primero el codigo QR; siga la guia de segundo factor que le puedo mostrar. 3) Estar registrado en la Gobernacion: el portal busca su cuenta en los registros de personal y contratos; si no lo encuentra le pedira su documento (paso de declaracion) o lo enviara a la mesa de servicio. 4) Un computador con navegador actualizado y unos 10 minutos de tiempo. El proceso completo tarda aproximadamente 10 minutos.',
 '/manuales/manual-firma-personal.pptx',
 ARRAY['requisitos de la firma', 'que necesito para firmar', 'antes de empezar'],
 false, false,
 '[{"label":"Activar mi firma","next_node_id":"keycloak_firma_activar"},
   {"label":"Segundo factor (QR)","next_node_id":"keycloak_2fa_menu"},
   {"label":"Que es mi firma","next_node_id":"keycloak_firma_que_es"}]'),

('keycloak_firma_activar', 'keycloak', 'Activar su firma electronica paso a paso',
 'Procedimiento exacto (pasos 1 a 5 del manual): 1) En el navegador escriba https://saga.cundinamarca.gov.co/apps/firmaelectronica/portal/ y oprima "Ingresar con mi cuenta institucional". 2) Escriba usuario y contrasena y oprima Continuar; despues escriba el codigo de 6 digitos de su celular (si es su primer ingreso, antes registre el codigo QR). 3) Entre a la pestana "Condiciones" con el titulo "Active su firma electronica": lea las condiciones hasta el final del recuadro; al final vera la version y la huella del documento, y el enlace "Uso del certificado" que explica para que puede usar su certificado. 4) Si el portal no lo encuentra en personal o contratos, antes de la casilla aparecera "Declare su documento de identidad": revise su nombre (no se puede cambiar, viene de su cuenta y es el nombre de su certificado), elija el tipo de documento (cedula de ciudadania, cedula de extranjeria o pasaporte), escriba el numero y marque la casilla bajo juramento; revise bien el numero. 5) Marque la casilla "Declaro que acepto las condiciones del servicio de firma electronica" y oprima "Aceptar y activar mi firma"; espere el mensaje "Estamos procesando su solicitud". Si oprima "No acepto", el portal guarda la constancia pero su firma NO se activa.',
 '/manuales/manual-firma-personal.pptx',
 ARRAY['activar mi firma', 'aceptar condiciones', 'aceptar los terminos', 'habilitar firma'],
 false, false,
 '[{"label":"Me aparece Un paso mas","next_node_id":"keycloak_firma_un_paso_mas"},
   {"label":"Declarar mi documento","next_node_id":"keycloak_firma_documento"},
   {"label":"Verificar mi firma","next_node_id":"keycloak_firma_verificar"}]'),

('keycloak_firma_un_paso_mas', 'keycloak', 'Mensaje Un paso mas',
 'Es normal ver el mensaje "Un paso mas" la primera vez y lo que hizo quedo guardado. Pasos exactos: 1) Oprima "Ingresar de nuevo con mi codigo". 2) El sistema lo devolvera a la pantalla de usuario y contrasena. 3) Repita su usuario, su contrasena y el codigo de 6 digitos de su celular. 4) Ya dentro, retome el paso donde quedo: entre a la pestana "Condiciones" y continue con la activacion de su firma.',
 '/manuales/manual-firma-personal.pptx',
 ARRAY['un paso mas', 'ingresar de nuevo con mi codigo'], false, false,
 '[{"label":"Activar mi firma","next_node_id":"keycloak_firma_activar"},
   {"label":"Ingreso habitual con codigo","next_node_id":"keycloak_2fa_ingreso"},
   {"label":"Menu de firma","next_node_id":"keycloak_firma_menu"}]'),

('keycloak_firma_documento', 'keycloak', 'Declare o corrija su documento de identidad',
 'DECLARAR (paso 4 de la activacion): cuando el portal no lo encuentra en los registros de personal o contratos: 1) Revise su nombre: viene de su cuenta institucional, no se puede cambiar y es el nombre que llevara su certificado. 2) Elija el tipo de documento: cedula de ciudadania, cedula de extranjeria o pasaporte. 3) Escriba el numero exacto de su documento. 4) Marque la casilla para declarar, bajo la gravedad del juramento, que ese documento es el suyo. 5) Revise bien el numero antes de continuar: la informacion escrita ahi es una declaracion suya. CORREGIR (mensaje "Correccion de su documento"): un administrador corrigio su numero de documento; compare los dos numeros: si ES el suyo, marque la casilla y oprima "Aprobar y aceptar": recibira un certificado nuevo y lo ya firmado no cambia; si NO es el suyo, oprima "Este no es mi documento" y contacte a la mesa de servicio.',
 '/manuales/manual-firma-personal.pptx',
 ARRAY['declarar mi documento', 'documento incorrecto', 'numero de documento', 'correccion de documento'],
 false, false,
 '[{"label":"Activar mi firma","next_node_id":"keycloak_firma_activar"},
   {"label":"Casos particulares","next_node_id":"keycloak_firma_casos"},
   {"label":"Menu de firma","next_node_id":"keycloak_firma_menu"}]'),

('keycloak_firma_verificar', 'keycloak', 'Compruebe que su firma esta activa',
 'PASO 6 - Constancia: cuando termine el proceso vera el mensaje verde "Su aceptacion quedo registrada" y la pantalla "Constancia de aceptacion" con: Estado: Aceptado; Version del acuerdo; Fecha y hora de la aceptacion; Huella del acuerdo; Certificado asociado. Puede volver a ver su constancia cuando quiera en la pestana "Condiciones". PASO 7 - Comprobacion: 1) Entre a la pestana "Mi firma" y revise: nombre, documento (parcialmente oculto), correo institucional y estado de enrolamiento: Aceptado. 2) Entre a la pestana "Certificado" y verifique: serial, valido desde (fecha de inicio) y valido hasta (fecha de vencimiento). Su firma esta LISTA si el estado dice "Aceptado" y el certificado aparece activo.',
 '/manuales/manual-firma-personal.pptx',
 ARRAY['verificar firma', 'mi firma esta activa', 'constancia', 'certificado activo'],
 false, false,
 '[{"label":"Casos particulares","next_node_id":"keycloak_firma_casos"},
   {"label":"Preguntas frecuentes","next_node_id":"keycloak_firma_faq"},
   {"label":"Menu de firma","next_node_id":"keycloak_firma_menu"}]'),

('keycloak_firma_casos', 'keycloak', 'Casos particulares del portal de firma',
 'Mensajes que puede ver y que hacer: 1) "Por ahora no es posible activar su firma electronica desde esta pantalla": el portal no pudo confirmar su identidad; contacte a la mesa de servicio para inscripcion o revision manual. 2) "Pendiente de aceptacion": ya tiene certificado pero falta aceptarlo; oprima "Revisar las condiciones" y despues "Aceptar las condiciones"; su certificado se mantiene igual. 3) "Todavia no esta vinculada": ya tiene un certificado emitido por la mesa; oprima "Vincular mi identidad de firma" y acepte en Condiciones; si dice "No necesita vincular nada aqui", active su firma en "Condiciones". 4) "Aun no tiene firma activa": primero active su firma aceptando las condiciones en "Condiciones"; despues podra ver las demas pestanas. 5) "Correccion de su documento": compare los dos numeros; si es el suyo marque y oprima "Aprobar y aceptar"; si no es el suyo oprima "Este no es mi documento" y contacte a la mesa de servicio. 6) El portal se demora al activar: NO repita ni recargue; espere unos minutos, revise "Condiciones" o "Mi firma"; si no aparece, abra un ticket en la mesa de servicio.',
 '/manuales/manual-firma-personal.pptx',
 ARRAY['pendiente de aceptacion', 'no se activa mi firma', 'no es posible activar', 'vincular mi identidad'],
 true, false,
 '[{"label":"Declarar mi documento","next_node_id":"keycloak_firma_documento"},
   {"label":"Verificar mi firma","next_node_id":"keycloak_firma_verificar"},
   {"label":"Activar mi firma","next_node_id":"keycloak_firma_activar"}]'),

('keycloak_firma_portal', 'keycloak', 'El portal despues del registro: pestanas',
 'Una vez registrado, estas son las pestanas del Portal de Firma Personal: 1) Mi firma: ver sus datos y el estado de su registro. 2) Identidad: saber si su cuenta esta vinculada a su firma. 3) Condiciones: ver su constancia de aceptacion o aceptar las condiciones si aun no lo ha hecho. 4) Certificado: consultar su certificado activo (estado, serial, fechas de validez y emisor) y su historial. 5) Ciclo de vida: ver la historia de su certificado: emision, renovacion, revocacion, etc. 6) Mis firmas: ver la lista de documentos que ha firmado, con fecha, aplicacion y detalle. 7) Validar documentos: comprobar documentos firmados y ver como revisarlos en Adobe Acrobat.',
 '/manuales/manual-firma-personal.pptx',
 ARRAY['pestanas del portal', 'ciclo de vida', 'mis firmas', 'validar documentos'],
 false, false,
 '[{"label":"Verificar mi firma","next_node_id":"keycloak_firma_verificar"},
   {"label":"Preguntas frecuentes","next_node_id":"keycloak_firma_faq"},
   {"label":"Menu de firma","next_node_id":"keycloak_firma_menu"}]'),

('keycloak_firma_faq', 'keycloak', 'Preguntas frecuentes de la firma',
 '1) Puede otra persona firmar por mi? NO: su firma es personal; no comparta su contrasena ni el codigo de 6 digitos de su celular. 2) Tengo que registrarme cada vez que firmo? NO: el registro se hace una sola vez. 3) Que pasa si cambio de celular? La mesa de ayuda restablece su segundo factor; su firma y sus documentos NO cambian. 4) Me aparece un error que no esta en esta guia: tome una captura de pantalla, NO repita el tramite y abra un ticket en la mesa de servicio para que lo revisen.',
 '/manuales/manual-firma-personal.pptx',
 ARRAY['preguntas frecuentes', 'otra persona puede firmar', 'faq'], false, false,
 '[{"label":"Menu de firma","next_node_id":"keycloak_firma_menu"},
   {"label":"Casos particulares","next_node_id":"keycloak_firma_casos"},
   {"label":"Segundo factor (QR)","next_node_id":"keycloak_2fa_menu"}]')
ON CONFLICT (id) DO NOTHING;

-- ---------------------- FRASES ANCLA (SEMILLA) -----------------------
-- embedding NULL de forma intencional: se vectoriza en el primer
-- arranque (auto-vectorizacion inicial) si OPENAI_API_KEY esta definida.
INSERT INTO intenciones_ancla
    (texto, sistema, tipo_intencion, nodo_destino_id)
VALUES
('como restablezco mi contrasena de keycloak', 'keycloak', 'duda_operativa', 'keycloak_password'),
('olvide mi clave', 'keycloak', 'duda_operativa', 'keycloak_password'),
('necesito cambiar mi contrasena', 'keycloak', 'solicitud_accion', 'keycloak_password'),
('me sale error 403 al entrar', 'keycloak', 'error_bloqueo', 'keycloak_403'),
('access denied en keycloak', 'keycloak', 'error_bloqueo', 'keycloak_403'),
('no tengo permiso para ver esa pagina', 'keycloak', 'error_bloqueo', 'keycloak_403'),
('necesito resetear mi doble factor', 'keycloak', 'solicitud_accion', 'keycloak_2fa'),
('me pide el codigo de verificacion en dos pasos', 'keycloak', 'error_bloqueo', 'keycloak_2fa'),
('perdi el telefono con mi autenticador', 'keycloak', 'error_bloqueo', 'keycloak_2fa'),
('donde veo mi cuenta de keycloak', 'keycloak', 'duda_operativa', 'keycloak_cuenta'),
('no puedo iniciar sesion en keycloak', 'keycloak', 'error_bloqueo', 'keycloak_login'),
('keycloak no me deja entrar', 'keycloak', 'error_bloqueo', 'keycloak_login'),
('tengo problemas al loguearme', 'keycloak', 'error_bloqueo', 'keycloak_login'),
('tengo problemas para iniciar sesion', 'keycloak', 'error_bloqueo', 'keycloak_login'),
('no puedo loguearme', 'keycloak', 'error_bloqueo', 'keycloak_login'),
('no puedo iniciar sesion', 'keycloak', 'error_bloqueo', 'keycloak_login'),
('no me deja iniciar sesion', 'keycloak', 'error_bloqueo', 'keycloak_login'),
('problemas para acceder a mi cuenta', 'keycloak', 'error_bloqueo', 'keycloak_login'),
('como entro a supervisa', 'supervisa', 'duda_operativa', 'supervisa_menu'),
('supervisa no me deja entrar', 'supervisa', 'error_bloqueo', 'supervisa_login'),
('no puedo loguearme en supervisa', 'supervisa', 'error_bloqueo', 'supervisa_login'),
('no puedo iniciar sesion en supervisa', 'supervisa', 'error_bloqueo', 'supervisa_login'),
('no puedo entrar a supervisa', 'supervisa', 'error_bloqueo', 'supervisa_login'),
('no puedo ingresar a supervisa', 'supervisa', 'error_bloqueo', 'supervisa_login'),
('no puedo iniciar sesion en proyecta', 'keycloak', 'error_bloqueo', 'keycloak_login'),
('no puedo entrar a proyecta', 'keycloak', 'error_bloqueo', 'keycloak_login'),
('olvide mi clave de supervisa', 'supervisa', 'duda_operativa', 'supervisa_clave'),
('no recuerdo mi clave de supervisa', 'supervisa', 'duda_operativa', 'supervisa_clave'),
('quiero crear un ticket', 'supervisa', 'solicitud_accion', 'supervisa_ticket'),
('como reporto un incidente', 'supervisa', 'solicitud_accion', 'supervisa_ticket'),
('necesito ayuda con la plataforma', NULL, 'ambiguo', 'clarificacion_global'),
-- --- Proyecta (rol director) ---
('que muestra el dashboard de proyecta', 'proyecta', 'duda_operativa', 'proyecta_dashboard'),
('donde veo los entregables atrasados', 'proyecta', 'duda_operativa', 'proyecta_dashboard'),
('cual es el avance promedio de los proyectos', 'proyecta', 'duda_operativa', 'proyecta_dashboard'),
('donde veo mis proyectos asignados', 'proyecta', 'duda_operativa', 'proyecta_proyectos'),
('como abro un proyecto en proyecta', 'proyecta', 'solicitud_accion', 'proyecta_proyectos'),
('que significa la columna avance', 'proyecta', 'duda_operativa', 'proyecta_proyectos'),
('como filtro los proyectos por estado', 'proyecta', 'duda_operativa', 'proyecta_filtros'),
('como filtro los proyectos por peti', 'proyecta', 'duda_operativa', 'proyecta_filtros'),
('filtrar proyectos por dependencia', 'proyecta', 'solicitud_accion', 'proyecta_filtros'),
('donde estan las notificaciones', 'proyecta', 'duda_operativa', 'proyecta_notificaciones'),
('no veo mis notificaciones', 'proyecta', 'error_bloqueo', 'proyecta_notificaciones'),
('como subo los documentos del proyecto', 'proyecta', 'solicitud_accion', 'proyecta_documentos'),
('el gestor me devolvio los documentos', 'proyecta', 'error_bloqueo', 'proyecta_documentos'),
('los documentos estan pendientes de verificacion', 'proyecta', 'error_bloqueo', 'proyecta_documentos'),
('como completo la informacion del proyecto', 'proyecta', 'solicitud_accion', 'proyecta_informacion'),
('que documentos pide el modulo uno', 'proyecta', 'duda_operativa', 'proyecta_informacion'),
('como registro al patrocinador', 'proyecta', 'solicitud_accion', 'proyecta_informacion'),
('como agrego fases hitos y entregables', 'proyecta', 'solicitud_accion', 'proyecta_informacion'),
('donde veo el avance del proyecto', 'proyecta', 'duda_operativa', 'proyecta_avance'),
('como veo el diagrama de gantt', 'proyecta', 'duda_operativa', 'proyecta_avance'),
('como agrego un riesgo a la matriz', 'proyecta', 'solicitud_accion', 'proyecta_riesgos'),
('donde descargo la matriz de riesgos en excel', 'proyecta', 'solicitud_accion', 'proyecta_riesgos'),
('donde estan las evidencias del proyecto', 'proyecta', 'duda_operativa', 'proyecta_evidencias'),
('como busco un documento en evidencias', 'proyecta', 'duda_operativa', 'proyecta_evidencias'),
('necesito ayuda con proyecta', 'proyecta', 'duda_operativa', 'proyecta_menu'),
-- --- Segundo factor con codigo QR (keycloak) ---
('como registro mi celular con codigo qr', 'keycloak', 'solicitud_accion', 'keycloak_2fa_primer_ingreso'),
('primer ingreso con codigo qr', 'keycloak', 'duda_operativa', 'keycloak_2fa_primer_ingreso'),
('instalar la aplicacion autenticadora', 'keycloak', 'solicitud_accion', 'keycloak_2fa_primer_ingreso'),
('el codigo de verificacion no es valido', 'keycloak', 'error_bloqueo', 'keycloak_2fa_codigo_invalido'),
('el codigo de 6 digitos no sirve', 'keycloak', 'error_bloqueo', 'keycloak_2fa_codigo_invalido'),
('me rechaza el codigo de autenticacion', 'keycloak', 'error_bloqueo', 'keycloak_2fa_codigo_invalido'),
('me bloqueo el ingreso por intentos', 'keycloak', 'error_bloqueo', 'keycloak_2fa_bloqueo'),
('el sistema me bloqueo la cuenta', 'keycloak', 'error_bloqueo', 'keycloak_2fa_bloqueo'),
('no puedo escanear el codigo qr', 'keycloak', 'error_bloqueo', 'keycloak_2fa_escanear'),
('no consigo escanear el qr', 'keycloak', 'error_bloqueo', 'keycloak_2fa_escanear'),
('cambie de celular y no genera codigos', 'keycloak', 'error_bloqueo', 'keycloak_2fa'),
('perdi mi celular', 'keycloak', 'error_bloqueo', 'keycloak_2fa'),
('me robaron el celular', 'keycloak', 'error_bloqueo', 'keycloak_2fa'),
('restablecer el segundo factor', 'keycloak', 'solicitud_accion', 'keycloak_2fa'),
('como ingreso la segunda vez con codigo', 'keycloak', 'duda_operativa', 'keycloak_2fa_ingreso'),
('comparti mi codigo de verificacion', 'keycloak', 'error_bloqueo', 'keycloak_2fa_seguridad'),
-- --- Firma electronica personal (keycloak) ---
('como activo mi firma electronica', 'keycloak', 'solicitud_accion', 'keycloak_firma_activar'),
('donde acepto las condiciones de la firma', 'keycloak', 'solicitud_accion', 'keycloak_firma_activar'),
('habilitar mi firma electronica', 'keycloak', 'solicitud_accion', 'keycloak_firma_activar'),
('que es la firma electronica personal', 'keycloak', 'duda_operativa', 'keycloak_firma_que_es'),
('que necesito para firmar documentos', 'keycloak', 'duda_operativa', 'keycloak_firma_requisitos'),
('requisitos para activar la firma', 'keycloak', 'duda_operativa', 'keycloak_firma_requisitos'),
('me sale un paso mas', 'keycloak', 'error_bloqueo', 'keycloak_firma_un_paso_mas'),
('el portal no encuentra mi documento', 'keycloak', 'error_bloqueo', 'keycloak_firma_documento'),
('necesito declarar mi documento de identidad', 'keycloak', 'solicitud_accion', 'keycloak_firma_documento'),
('el portal me pide corregir mi documento', 'keycloak', 'error_bloqueo', 'keycloak_firma_documento'),
('como verifico que mi firma este activa', 'keycloak', 'duda_operativa', 'keycloak_firma_verificar'),
('donde veo mi constancia de aceptacion', 'keycloak', 'duda_operativa', 'keycloak_firma_verificar'),
('el portal se demora en activar mi firma', 'keycloak', 'error_bloqueo', 'keycloak_firma_casos'),
('no encuentra mi cuenta en el portal de firma', 'keycloak', 'error_bloqueo', 'keycloak_firma_casos'),
('puede otra persona firmar por mi', 'keycloak', 'duda_operativa', 'keycloak_firma_faq'),
('que pestanas tiene el portal de firma', 'keycloak', 'duda_operativa', 'keycloak_firma_portal'),
('donde veo mis firmas realizadas', 'keycloak', 'duda_operativa', 'keycloak_firma_portal')
ON CONFLICT DO NOTHING;

-- Ajuste de ruta: pedir el codigo de verificacion en dos pasos es el
-- flujo de ingreso habitual, no el restablecimiento.
UPDATE intenciones_ancla
   SET nodo_destino_id = 'keycloak_2fa_ingreso', updated_at = now()
 WHERE texto = 'me pide el codigo de verificacion en dos pasos';
