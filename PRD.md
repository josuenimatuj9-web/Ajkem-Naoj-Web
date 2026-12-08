# PRD – Sistema web del Colectivo Ajkem Na'oj

Nov 28, 2026 · @JosueNima

## Resumen

En 4 semanas (≈20 horas) se entrega un sistema web con inicio de sesión por roles y el módulo de **Finanzas completo**: control de pagos del mes, recibos digitales con sello, registro de huéspedes y cuadre mensual automático. Proyectos, Infraestructura y Asuntos internos quedan con un apartado básico y su lista de funciones para fases posteriores.

|Dato|Valor|
|-|-|
|Organización|Colectivo Ajkem Na'oj, 7a. Avenida 2-63, Colonia El Tesoro, Zona 2, Mixco|
|Responsable técnico|Comisión de infraestructura (autor de este PRD)|
|Usuarios|14 integrantes (puede crecer), 2 coordinadores-administradores que rotan|
|Plazo|4 sprints de 1 semana, 5 h por semana|
|Forma de trabajo|Claude Code desde la terminal (CLI), un sprint a la vez|
|Estado|Borrador para revisión de la coordinación y Finanzas|

## 1\. Problema y contexto

La información del colectivo está dispersa entre chats de WhatsApp, recibos en papel y actas escritas a mano, y cada comisión repite trabajo manual cada mes.

El colectivo vive de la cuota mensual que cada integrante aporta (Q200 según la Norma 4 del reglamento), más lo que pagan los huéspedes. Con eso se pagan energía, agua, internet y basura, y se ahorra un capital para proyectos.

Dolores concretos hoy:

* **Recibos:** hacerlos a mano toma cerca de 2 horas cada mes, escribiendo uno por uno quién pagó cuota y huéspedes.
* **Cuadre mensual:** se arma a mano en un acta (ejemplo: Cuadre julio 2026). Es largo, propenso a errores de suma y cada mes hay que decidir a quién le toca.
* **Validación de pagos:** ocurre en el chat grupal de Finanzas (foto de boleta o aviso de efectivo) y no queda un registro ordenado.
* **Proyectos:** debe hacer al menos 2 publicaciones al mes y dar seguimiento a los proyectos, sin un lugar común donde verlos.
* **Rotación:** la coordinación cambia periódicamente y el conocimiento se pierde en cada relevo.

El proyecto empieza por Finanzas porque es el dolor más frecuente y medible, pero se diseña desde el inicio para crecer a las 4 comisiones.

## 2\. Objetivos medibles

|Objetivo|Cómo se mide|Meta|
|-|-|-|
|Emitir los recibos del mes rápido|Tiempo desde abrir el sistema hasta enviar todos los recibos|Menos de 20 minutos (hoy ≈2 h)|
|Cuadre mensual automático|El cuadre se genera sin sumar a mano|Cuadre de diciembre 2026 generado por el sistema y cuadrado al centavo|
|Cero errores de numeración|Recibos con número repetido o saltado|0|
|Información en un solo lugar|Pagos, huéspedes y egresos del mes consultables en el sistema|100 % de los movimientos de diciembre registrados|
|Proyecto heredable|Un coordinador nuevo usa el sistema con el manual|Relevo sin ayuda del técnico|

## 3\. Usuarios, roles y permisos

Cada persona entra con su usuario y ve solo lo que le corresponde: los coordinadores ven todo, cada integrante ve su comisión y todos ven Proyectos.

|Rol|Quién|Puede|
|-|-|-|
|Técnico (superadmin)|Quien desarrolla y mantiene el sistema|Todo, incluida configuración técnica, respaldos y recuperar acceso de administradores|
|Coordinador (admin)|2 integrantes de la coordinación vigente|Ver y editar las 4 comisiones; crear, desactivar y asignar usuarios a comisiones; cambiar cuota, tarifa de huésped y mora; cerrar el cuadre del mes|
|Integrante de Finanzas|Miembros de la comisión|Registrar huéspedes y pagos, marcar recibido y comprobado, emitir recibos, registrar egresos, preparar el cuadre|
|Integrante de otra comisión|Miembros de Infraestructura, Asuntos internos o Proyectos|Ver y editar el apartado de su comisión|
|Todo integrante|Cualquier usuario activo|Ver anuncios y proyectos; consultar sus propios pagos y recibos (fase 2)|

Reglas de roles:

* **El rol de coordinador es temporal**, con fecha de inicio y fin. Al terminar el periodo, el sistema devuelve a la persona a su comisión sin borrar su historial.
* **El relevo** se hace desde una pantalla: el coordinador saliente (o el técnico) asigna a los 2 entrantes. Siempre debe haber al menos 2 coordinadores activos (Norma 1a).
* **Una persona puede estar en varias comisiones** (la Norma 2 exige al menos una).
* **Nada se borra físicamente:** los usuarios se desactivan para conservar quién validó cada pago.

## 4\. Alcance y fuera de alcance

Este mes entra Finanzas completo más la base común; las otras comisiones reciben solo una página básica. Las funciones de cada comisión salen de la Norma 2 del reglamento.

|Módulo|Funciones según el reglamento|En este mes (MVP)|Después|
|-|-|-|-|
|Núcleo|Datos de integrantes, listado de comisiones|Login, usuarios, roles, comisiones, relevo de coordinación, configuración de cuotas, bitácora|Recuperar contraseña por correo|
|Finanzas|Cobra cuotas, controla huéspedes, paga servicios, contabilidad, listados de ingresos y gastos, morosos, presupuesto, financia comisiones|Pagos del mes, huéspedes, recibos con sello, enlace de WhatsApp, egresos, depósitos, cuadre mensual y PDF del acta|Morosidad y alerta de 3 meses, presupuesto, envío automático por WhatsApp|
|Proyectos|Consensúa propuestas, planifica actividades, realiza gastos de proyectos|Tablero de anuncios y lista de proyectos con estado y responsable|Calendario de publicaciones (2 al mes), presupuesto por proyecto|
|Infraestructura|Reparaciones, inventario, fugas, internet, mejoras, talleres, compras, control de llaves|Página básica: lista de reportes de reparación|Inventario, control de llaves, compras|
|Asuntos internos|Conflictos, reglamento, salud y acoso, datos de integrantes, aniversario, nuevos integrantes, página web y Facebook|Página básica: avisos y reglamento en línea|Ingreso de nuevos integrantes, constancias de estudio|

**Fuera de alcance este mes:**

* Envío automático de WhatsApp con la API oficial (se usa el enlace `wa.me` con el mensaje listo).
* Registro de casos de salud, acoso o conflictos: son datos muy sensibles y requieren su propio diseño de privacidad.
* Pagos en línea, conexión con el banco y app móvil nativa (la web será responsive).

## 5\. Historias de usuario con criterios de aceptación

Cada historia está terminada cuando se cumplen todos sus criterios. Las marcadas con prioridad A son el mínimo para dar el mes por logrado.

|ID|Prioridad|Como…|Quiero…|Criterios de aceptación|
|-|-|-|-|-|
|HU-01|A|integrante|iniciar sesión con usuario y contraseña|Solo veo los módulos de mis comisiones y Proyectos; con contraseña incorrecta no entro; la contraseña se guarda cifrada|
|HU-02|A|coordinador|crear usuarios y asignarlos a comisiones|Puedo crear, desactivar y mover usuarios; un usuario desactivado no puede entrar pero su historial se conserva|
|HU-03|A|coordinador|traspasar la coordinación a los 2 nuevos|Al confirmar, los entrantes son admin y los salientes vuelven a su comisión; nunca quedan menos de 2 coordinadores|
|HU-04|A|integrante de Finanzas|registrar los huéspedes de un integrante en el mes|Se guarda anfitrión, nombre del huésped, noches y monto; el total del integrante se recalcula|
|HU-05|A|integrante de Finanzas|marcar un pago como recibido y luego comprobado|No se puede comprobar sin estar recibido; se guarda método (depósito o efectivo), número de boleta, quién validó y cuándo|
|HU-06|A|integrante de Finanzas|que al comprobar se genere el recibo|El recibo tiene número correlativo único, sello virtual, código de verificación y el desglose separado de cuota y huéspedes, con el formato del machote actual|
|HU-07|A|integrante de Finanzas|enviar el recibo por WhatsApp|Se descarga el PDF y se abre el chat del integrante (+502) con el mensaje escrito; queda marcado como enviado|
|HU-08|A|integrante de Finanzas|registrar los egresos del mes por categoría|Puedo elegir Servicios, Infraestructura, Proyectos o Devolución de depósito, con monto, fecha y comprobante opcional|
|HU-09|A|integrante de Finanzas|generar el cuadre del mes|El saldo anterior viene del mes previo; ingresos y egresos se suman solos; el saldo actual cuadra con bancos + efectivo o muestra la diferencia|
|HU-10|A|coordinador|cerrar el mes|Un mes cerrado no se puede editar; se descarga el PDF para el acta; reabrirlo queda registrado en la bitácora|
|HU-11|B|coordinador|cambiar la cuota mensual o la tarifa de huésped|El cambio aplica desde el mes que indico; los recibos y cuadres anteriores no cambian|
|HU-12|B|integrante de Finanzas|registrar un pago atrasado, con o sin mora|Indico a qué mes corresponde; el cuadre lo muestra en su propia sección|
|HU-13|B|integrante|ver anuncios y proyectos|Veo el tablero de Proyectos con título, estado, responsable y fecha|
|HU-14|C|integrante de Infraestructura o Asuntos internos|publicar un aviso o reporte en mi página|Se guarda con autor y fecha y lo ve mi comisión y la coordinación|

## 6\. Reglas de negocio

El cuadre sí es viable en la web: todas sus cifras salen de pagos y egresos ya registrados, y el de julio 2026 se reproduce exacto con estas reglas.

### Pagos y recibos

1. La cuota mensual vigente es Q200 (Norma 4). Solo un coordinador la cambia, con fecha de inicio; los meses anteriores conservan su valor.
   * La cuota es ajustable por integrante y mes, con motivo obligatorio (permiso especial de Finanzas para pagar la mitad, o ingreso a mitad de mes: Q100). Solo mientras el pago está pendiente y queda en la bitácora.
2. Hay **un pago por integrante y mes**. Se permite pago parcial (en julio, Claudia pagó Q100) y el sistema muestra el saldo pendiente.
3. Un pago sigue el orden: pendiente → recibido → comprobado. Solo al comprobar se emite el recibo.
4. El número de recibo es correlativo, único y nunca se reutiliza. Un recibo con error se **anula** (queda registrado) y se emite otro; no se borra.
5. El recibo separa cada concepto en su propia línea: cuota del mes, huéspedes, pago atrasado y mora.
6. El recibo lleva sello virtual y un código de verificación; la cantidad se escribe también en letras.
7. Un pago de un mes anterior se registra en el mes en que entra el dinero, indicando a qué mes corresponde.
8. La mora es de Q50 por pago atrasado (julio 2026). Finanzas decide si se cobra; el cuadre la separa en "con mora" y "sin mora".
9. Si una persona debe 3 meses, el sistema la marca para justificarse ante la asamblea (Norma 4).

### Huéspedes

1. Cada huésped se registra con el integrante anfitrión, su nombre, fechas o noches y monto. Varía cada mes.
2. Tarifa de huéspedes (vigente desde julio 2026): Q30 por noche, o Q350 por mes completo (en julio, Salomón pagó Q350). El monto no se escribe a mano: sale de las noches o del mes completo.
3. Un huésped puede pagar directamente sin anfitrión integrante (en julio, Salomón pagó Q350).
4. Máximo habitual: 6 huéspedes a la vez (Norma 7d); el sistema avisa si se supera, no lo impide.

### Cuadre mensual

El cuadre sigue la misma estructura del acta actual:

|Bloque|Contenido|De dónde sale|
|-|-|-|
|Saldo anterior|Saldo actual del mes previo cerrado|Automático|
|Ingresos del mes|Cuotas del mes, pagos atrasados sin mora, pagos atrasados con mora, huéspedes|Automático desde pagos comprobados|
|Egresos|Servicios (energía, agua, basura, internet, comisión bancaria), Infraestructura, Proyectos, Devolución de depósitos|Registrados por Finanzas|
|Saldo actual|Saldo anterior + ingresos − egresos|Automático|
|Conciliación|Saldo en bancos + efectivo en caja|Lo ingresa Finanzas; debe ser igual al saldo actual|

Comprobación con julio 2026:

```latex
23{,}263.49 + 4{,}420.00 - 2{,}579.68 = 25{,}103.81 = 22{,}785.31\\\\,(\\\\text{bancos}) + 2{,}318.50\\\\,(\\\\text{efectivo})
```

Reglas del cuadre:

1. Si saldo actual y bancos + efectivo no coinciden, el sistema muestra la diferencia y no permite cerrar el mes sin una nota.
2. Un mes cerrado queda bloqueado. Reabrirlo solo lo hace un coordinador y queda en la bitácora.
3. Los depósitos de ingreso (incluidas llaves) se registran por integrante, para saber cuánto devolver cuando sale.
4. El cuadre se exporta a PDF con el formato del acta y queda guardado en el sistema.

## 7\. Modelo de datos

El esquema anterior (estudiantes, usuarios, pagos, recibos, gastos) se amplía para cubrir roles, huéspedes, depósitos y el cierre del cuadre. Integrantes y usuarios se unen en una sola tabla, porque cada integrante es también quien inicia sesión.

|Tabla|Padre (FK)|Campos clave|Para qué|
|-|-|-|-|
|integrantes|—|nombre, teléfono, correo, carrera, fecha de ingreso, activo, usuario, contraseña cifrada|Personas del colectivo y su acceso|
|comisiones|—|nombre (Finanzas, Infraestructura, Asuntos internos, Proyectos)|Catálogo de las 4 comisiones|
|membresias|integrantes, comisiones|rol (miembro o coordinador de comisión), desde, hasta|Quién está en qué comisión|
|periodos\_coordinacion|integrantes|desde, hasta|Coordinadores-administradores vigentes y su historial|
|tarifas|—|tipo (cuota, huésped, mora), monto, vigente desde|Cambios de cuota sin alterar el pasado|
|pagos|integrantes, comprobantes|mes, mes al que corresponde, concepto, monto esperado, monto pagado, método, boleta (número y/o imagen), estado, recibido por y fecha, validado por y fecha, nota de cuota distinta|Cada cobro de cuota, atraso o mora|
|huespedes|integrantes (anfitrión, opcional), comprobantes|mes, nombre del huésped, noches o mes completo, monto, pagado, anulado y motivo; si no tiene anfitrión: método, boleta, quién validó y fecha de pago|Registro mensual de visitas|
|comprobantes|integrantes (quién la subió)|imagen de la boleta (achicada, dentro de la base), tipo, tamaño, fecha|Prueba de cada depósito|
|recibos|pagos o huéspedes sin anfitrión|número único, fecha, código de verificación, copia de lo que dice (recibido de, monto, conceptos), emitido por, anulado (motivo, quién y cuándo), enviado por WhatsApp|Recibos emitidos|
|depositos|integrantes|concepto (ingreso, llaves), monto, devuelto|Lo que se devuelve al salir|
|egresos|—|mes, categoría, concepto, monto, fecha, registrado por|Gastos del mes|
|cierres\_mes|—|mes, saldo anterior, ingresos, egresos, saldo, bancos, efectivo, nota, cerrado por|Cuadre congelado y su PDF|
|publicaciones|comisiones|título, texto, estado, responsable, fecha|Anuncios y proyectos (MVP de las otras comisiones)|
|bitacora|integrantes|acción, tabla, registro, fecha|Quién cambió qué y cuándo|

Restricciones importantes: integrante + mes + concepto es único en pagos; el número de recibo es único; un mes con cierre no acepta cambios en pagos, huéspedes ni egresos.

## 8\. Requisitos no funcionales y tecnología

Un monolito modular en Python: una sola aplicación, un módulo por comisión, fácil de entender y de heredar.

|Requisito|Decisión|
|-|-|
|Privacidad|Teléfonos y correos solo visibles para Finanzas y coordinación; contraseñas cifradas; HTTPS obligatorio; los datos sensibles de salud o acoso no entran en esta versión|
|Respaldos|Copia automática diaria de la base de datos, guardando al menos 30 días; prueba de restauración una vez al mes|
|Costo|Cercano a cero: hosting con plan gratuito o de bajo costo (se elige en el Sprint 4 y se verifica el precio en ese momento)|
|Heredable|Manual de usuario para coordinadores, README técnico, `CLAUDE.md` y código en un repositorio Git del colectivo, no en una cuenta personal|
|Uso en celular|Diseño responsive: la mayoría lo usará desde el teléfono|
|Idioma|Todo en español; montos en quetzales con 2 decimales|
|Exactitud|Montos guardados como decimales exactos (no `float`), para que el cuadre dé al centavo|

Tecnología propuesta, elegida para alguien que sabe Python y clases:

|Capa|Herramienta|Por qué|
|-|-|-|
|Backend|Python + FastAPI|Aprovecha lo que ya sabes; rutas claras|
|Páginas|Plantillas Jinja2 + HTMX|HTML generado desde Python, sin aprender un framework de JavaScript|
|Base de datos|SQLite con SQLAlchemy (migrable a PostgreSQL)|Un solo archivo, fácil de respaldar|
|Migraciones|Alembic|Cambiar tablas sin perder datos|
|PDF|WeasyPrint|Recibos y cuadre desde HTML con el estilo del machote|
|Pruebas|pytest|Verificar reglas como el cuadre de julio|
|Versiones|Git + GitHub|Historial y relevo del proyecto|

## 9\. Riesgos y preguntas abiertas

|Riesgo|Efecto|Plan|
|-|-|-|
|5 h por semana es poco|Sprints que se alargan|Las historias C se mueven al siguiente mes; nunca se recorta la prueba del cuadre|
|Sprints 3 y 4 caen en semanas de fin de año|Menos tiempo disponible|Dejar la publicación en línea para la primera semana de enero si hace falta|
|El técnico deja el colectivo|Nadie sabe mantenerlo|Rol técnico transferible, manual, repositorio del colectivo y `CLAUDE.md`|
|Coordinadores olvidan la contraseña|Nadie administra|El técnico restablece accesos; siempre 2 coordinadores activos|
|Pérdida de datos|Se pierde la contabilidad|Respaldo diario y PDF de cada cierre|
|Datos personales expuestos|Daño a integrantes|Permisos por rol, HTTPS, nada sensible fuera de lo necesario|

Preguntas para la coordinación y Finanzas:

* \[x] Tarifa de huéspedes: ¿se oficializa Q30 por huésped (práctica actual) o se aplica Q20 por día del reglamento?
Respuesta: Son 30 por noche. ¿Qué cuenta como "un huésped": por noche o por visita? Respuesta: Es por noche.
* \[x] Mora: ¿siempre es Q50? Respuesta: SI. ¿Desde qué día del mes un pago se considera atrasado y quién decide perdonarla? Respuesta: Al comienzo de cada mes. Finanzas decide no cobrarla según la autorización de todos los integrantes en la reunión quincenal, y anota el motivo. Se cobra una sola vez por mes atrasado; el atrasado se puede pagar por partes y lleva su propio recibo.
* \[ ] Depósito de ingreso: ¿cuánto es (en julio se devolvieron Q100 y Q200) y cuánto el de llaves (Q30)? Respuesta: Finanzas aprueba que se devuelva 100 si ya pasaron 10 días del siguiente mes que no se ha pagado pero se retira tarde el huésped. Son 200 si se retira antes de acabar el mes o si solo han pasado 9 días.
* \[ ] Rotación de coordinación: el reglamento (Norma 1b) dice cada 4 meses; en la práctica se mencionó cada semestre. ¿Cuál se usa? En la practica es 6 meses, debemos corregir eso en el reglamento.
* \[ ] ¿Quién más de Finanzas registrará pagos, además del responsable de recibos? Respuesta: Todos los de fiananzas pueden pero solo uno vela que se cumpla.
* \[ ] ¿Los integrantes podrán ver sus propios pagos y recibos? (propuesto para fase 2) Respuesta: Si para que se acuerden que han pagado o si aun tienen pendiente el pago.

## 10\. Plan por sprints y definición de terminado

Cuatro sprints de una semana (5 h cada uno) entre el 30 de noviembre y el 27 de diciembre de 2026; el sistema se acepta cuando reproduce el cuadre de julio al centavo.

\[embedded content: plan de 4 sprints · una prueba de aceptación]

El Sprint 3 no se da por cerrado hasta que el sistema, con los datos de julio cargados, muestre saldo Q25,103.81 igual a bancos + efectivo.

### Backlog

|ID|Sprint|Tarea|Historias|
|-|-|-|-|
|S1-01|1|Instalar Git y Claude Code, crear repositorio con `PRD.md`, `BACKLOG.md` y `CLAUDE.md`|—|
|S1-02|1|Crear el proyecto FastAPI y las tablas con migraciones|—|
|S1-03|1|Cargar los 14 integrantes y las 4 comisiones|—|
|S1-04|1|Login, roles y menú según comisión|HU-01|
|S2-01|2|Pantalla del mes: lista de integrantes con huéspedes y total|HU-04|
|S2-02|2|Recibido y comprobado con método, boleta y quién validó|HU-05|
|S2-03|2|Recibo PDF con el machote, sello, número y código|HU-06|
|S2-04|2|Botón de WhatsApp y marca de enviado|HU-07|
|S3-01|3|Registro de egresos por categoría y depósitos|HU-08|
|S3-02|3|Pagos atrasados con y sin mora|HU-12|
|S3-03|3|Cuadre automático, conciliación, cierre y PDF; prueba con julio|HU-09, HU-10|
|S4-01|4|Panel de coordinación: usuarios, comisiones, relevo, tarifas y bitácora|HU-02, HU-03, HU-11|
|S4-02|4|Tablero de Proyectos y páginas básicas de las otras comisiones|HU-13, HU-14|
|S4-03|4|Publicar en línea con HTTPS y respaldo diario|—|
|S4-04|4|Manual de coordinadores y README técnico|—|

### Definición de terminado

Una tarea está terminada cuando:

* \[ ] Cumple los criterios de aceptación de su historia.
* \[ ] Las pruebas con pytest pasan, incluida la del cuadre de julio cuando aplique.
* \[ ] Se probó en celular y en computadora.
* \[ ] No expone datos personales a quien no tiene permiso.
* \[ ] Está en Git con un mensaje claro y marcada en `BACKLOG.md`.

El proyecto del mes está terminado cuando el cuadre de noviembre o diciembre 2026 se genera en el sistema, coincide con el hecho a mano y la coordinación lo aprueba.

