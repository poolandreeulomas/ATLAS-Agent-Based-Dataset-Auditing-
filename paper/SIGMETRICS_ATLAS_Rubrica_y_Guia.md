# SIGMETRICS / POMACS — Rúbrica científica y guía de preparación del paper de ATLAS

**Versión:** 1.0  
**Fecha de preparación:** 17 de diciembre de 2026  
**Objetivo:** utilizar esta guía como documento interno de diseño, evaluación y revisión *pre-submission* para una posible contribución de ATLAS a ACM SIGMETRICS 2027, especialmente al track **Measurement & Applied Modeling**.

> **Importante:** esta guía no es una rúbrica oficial de SIGMETRICS ni un predictor de aceptación. La convocatoria no publica una hoja de evaluación con pesos, puntuaciones o umbrales de aceptación. La checklist de este documento es una rúbrica interna, construida a partir de la convocatoria oficial, la tesis de ATLAS y la literatura relevante. Completarla no garantiza aceptación; sí ayuda a detectar debilidades científicas y de presentación antes de enviar el trabajo.

---

## 0. Cómo utilizar este documento

El documento separa cuatro capas que no deben confundirse:

1. **Requisitos oficiales:** reglas expresas de SIGMETRICS 2027 sobre alcance, formato, anonimato, reproducibilidad, ética y envío.
2. **Encaje científico:** cómo formular el problema de auditoría de benchmarks NIDS para que constituya una contribución empírica o aplicada de *Measurement & Applied Modeling*.
3. **Rúbrica científica interna:** las preguntas que el manuscrito debe poder responder de forma sólida y defendible.
4. **Plan experimental específico de ATLAS:** qué evidencias hacen falta para respaldar la contribución metodológica y la herramienta.

La guía está construida usando como contexto la tesis *Identifying Design Flaws in Network Intrusion Detection Datasets with Agent-based Analysis* (Pol Andreu Lomas, UPC, junio de 2026) y una lectura de los trabajos centrales de su bibliografía. La tesis es la fuente principal para describir el problema, los objetivos y el diseño original de ATLAS. La literatura externa se utiliza para situar ese problema y delimitar qué puede reclamar ATLAS.

Esta guía está dirigida al **paper de investigación SIGMETRICS/POMACS**, no a una descripción breve de herramienta para *Performance Evaluation Review* (PER). PER puede seguir siendo una vía editorial distinta, pero aquí la vara de medida es la investigación original para SIGMETRICS.

---

# PARTE I — Contexto del problema y posicionamiento de ATLAS

## 1. Qué problema aborda realmente ATLAS

### 1.1. El objeto de estudio no es el clasificador, sino el benchmark

La tesis parte de una cuestión metodológica: la evaluación de sistemas NIDS basados en machine learning depende de datasets que no son representaciones neutrales de las redes reales. Los datasets se construyen mediante una cadena de decisiones —generación de tráfico benigno y malicioso, configuración de infraestructura, ejecución de ataques, captura de paquetes, agregación en flujos, extracción de features y asignación de etiquetas—. Cada etapa puede introducir características que no representan de forma fiel el fenómeno que el benchmark pretende medir.

Un modelo entrenado con esos datos puede aprender regularidades accidentales del proceso de generación o de la representación. Por tanto, un buen resultado en el benchmark no demuestra necesariamente que el modelo haya aprendido patrones generalizables del comportamiento de los ataques.

El problema central para ATLAS es que **identificar e interpretar esos patrones requiere un proceso de investigación**, no solo calcular estadísticas. Hay que observar señales, formular explicaciones posibles, elegir análisis, recoger evidencia, contrastar explicaciones alternativas y decidir si lo observado es un artefacto potencial, una propiedad estructural legítima o simplemente una señal ambigua.

### 1.2. La contribución no necesita ser un nuevo tipo de *design smell*

El paper no tiene que presentar una séptima familia de *design smells* para ser original. La contribución puede consistir en una metodología y una herramienta que sistematizan un trabajo de auditoría que, en la literatura considerada por la tesis, requiere análisis manual especializado y combina inspección de datos, heurísticas y contexto de dominio.

La afirmación científica que conviene defender es más acotada:

> ATLAS implementa y evalúa una metodología de auditoría de benchmarks NIDS basada en investigación iterativa guiada por hipótesis, análisis determinista y recogida trazable de evidencia, con el objetivo de ayudar a investigadores a identificar e investigar propiedades potencialmente problemáticas de datasets tabulares de flujos.

La contribución debe presentarse como una **metodología de auditoría materializada en un framework**, y no como «un conjunto de agentes LLM». La arquitectura multiagente es una decisión técnica que debe justificarse por lo que permite conseguir y por su contribución medida.

### 1.3. Qué no debe afirmarse sin evidencia adicional

No se debe afirmar que:

- ATLAS demuestra que un dataset completo es inválido para cualquier uso.
- Toda correlación fuerte implica *leakage*, *shortcut learning* o un *design smell*.
- Un patrón estadístico observado tiene necesariamente una causa concreta en el proceso de generación del dataset.
- ATLAS valida de forma definitiva la corrección del *ground truth*.
- ATLAS identifica todas las familias de *data design smells* definidas por Flood et al.
- ATLAS demuestra que las métricas de los clasificadores están infladas, salvo que se midan los efectos en evaluaciones de modelos.
- ATLAS generaliza a cualquier dataset de red solo porque se haya probado en CICIDS2017 y UNSW-NB15.

Conviene distinguir siempre entre **señal observable**, **hipótesis explicativa**, **evidencia de apoyo** y **conclusión validada**.

---

## 2. Qué aporta la literatura que enmarca el problema

Esta sección resume la función que cumple cada trabajo en el argumento del paper. No pretende reemplazar una revisión bibliográfica exhaustiva: antes del envío habrá que actualizar el estado del arte y volver a comprobar las versiones y referencias exactas.

### 2.1. Ring et al. (2019): la calidad y selección de datasets NIDS como problema

* A Survey of Network-Based Intrusion Detection Data Sets* presenta una revisión de datasets de detección de intrusiones y los caracteriza mediante 15 propiedades agrupadas en categorías como volumen de datos y entorno de captura. Su utilidad para ATLAS es establecer que la idoneidad de un dataset depende de mucho más que su tamaño o de que tenga etiquetas: importan el entorno, el tipo de datos, la forma de captura y las características de los registros.

**Función en el paper:** contextualizar el papel de los datasets como infraestructura experimental y mostrar que caracterizar y seleccionar benchmarks es una tarea metodológica por derecho propio.

### 2.2. Geirhos et al. (2020): fundamento conceptual de *shortcut learning*

*Shortcut Learning in Deep Neural Networks* describe reglas de decisión que pueden producir buenos resultados en benchmarks estándar, pero fallar al cambiar las condiciones de evaluación. El concepto ayuda a explicar por qué un modelo puede aprovechar regularidades fáciles y no robustas, en lugar de capturar el fenómeno que se quería aprender.

**Función en el paper:** proporcionar el fundamento general para entender por qué una propiedad accidental del dataset puede ser problemática. No debe utilizarse como prueba de que una señal concreta encontrada por ATLAS sea efectivamente un *shortcut*.

### 2.3. Jacobs et al. (CCS 2022): Trustee y la perspectiva centrada en el modelo

*AI/ML for Network Security: The Emperor Has No Clothes* introduce **Trustee**, un framework que toma como entrada un modelo de ML de caja negra y su dataset de entrenamiento y produce una explicación mediante un árbol de decisión interpretable y un *trust report*. Su foco es detectar indicios de *model underspecification*: *shortcut learning*, correlaciones espurias y vulnerabilidad a datos *out-of-distribution*.

Hay dos matices importantes para posicionar correctamente ATLAS:

1. **Trustee es principalmente model-centric.** Inspecciona un modelo ya entrenado y sus decisiones. ATLAS, en cambio, intenta investigar el dataset como objeto de auditoría, sin necesitar que el usuario proporcione un clasificador entrenado.
2. **El trust report no constituye por sí solo un diagnóstico automático definitivo.** Jacobs et al. explican que apunta a aspectos potencialmente problemáticos que requieren examen por parte de una persona con conocimiento de dominio. El trabajo muestra, además, que investigar la causa de algunos atajos puede requerir inspeccionar PCAPs y el comportamiento del tráfico.

**Función en el paper:** situar el problema de los atajos en NIDS y distinguir una herramienta de inspección de modelos de una metodología de auditoría de datos. No conviene describir Trustee como un auditor general de datasets ni afirmar que ATLAS lo sustituye. Son enfoques relacionados y potencialmente complementarios.

### 2.4. Flood et al. (EuroS&P 2024): el antecedente más directo

*Bad Design Smells in Benchmark NIDS Datasets* es el trabajo de referencia principal para ATLAS. Analiza manualmente siete datasets NIDS ampliamente citados y propone seis *data design smells*:

1. **Poor data diversity** — variación insuficiente del tráfico de ataque.
2. **Highly dependent features** — features que separan de forma inusualmente fuerte ciertas clases o están excesivamente asociadas a la etiqueta.
3. **Unclear ground truth** — incertidumbre sobre si el tráfico etiquetado como malicioso representa realmente el comportamiento de ataque.
4. **Traffic collapse** — colapso de la diversidad del tráfico, potencialmente por fallos o configuraciones de ejecución.
5. **Artificial diversity** — variabilidad introducida por artefactos de red, por ejemplo, retransmisiones o condiciones inestables.
6. **Wrong labels** — asignación incorrecta de etiquetas.

Flood et al. agrupan los olores en tres grandes grupos: tráfico mal etiquetado, artefactos de simulación y tráfico altamente repetitivo. Su proceso manual es iterativo: seleccionar flujos CSV, localizarlos en los PCAP, comprobar etiquetas, examinar estadísticas y comparar flujos. Además, proponen heurísticas automatizadas sobre datos CSV para estimar la prevalencia de determinados problemas. La inspección PCAP sigue siendo necesaria para ciertos fenómenos, especialmente *artificial diversity*.

El trabajo también analiza más de 65 clases de ataque en los siete datasets, estudia 38 papers y examina cuatro trabajos en profundidad para mostrar cómo los *design smells* pueden afectar a resultados de investigación.

**Implicaciones para ATLAS:**

- Flood proporciona una taxonomía y un antecedente de auditoría que ATLAS debe reconocer y comparar.
- Flood no es simplemente «una herramienta de heurísticas»: combina auditoría manual, heurísticas automatizadas e interpretación de dominio.
- Sus heurísticas son una referencia de baseline para las familias y señales que realmente cubren; no constituyen una solución genérica para todos los defectos posibles.
- Un *smell* es un indicador de una posible decisión de diseño problemática, no necesariamente una prueba causal de un defecto.
- Algunas conclusiones de Flood dependen de información no disponible en la representación tabular de ATLAS.

**Función en el paper:** establecer el problema, definir parte del catálogo de referencia y proporcionar un baseline para las auditorías que sean reproducibles con las mismas entradas y supuestos.

### 2.5. Trabajos adicionales sobre CICIDS2017 y UNSW-NB15

**Lanvin et al. (2023), *Errors in the CICIDS2017 Dataset and the Significant Differences in Detection Performances It Makes*.** Este trabajo estudia problemas de etiquetado y captura en CICIDS2017 —incluyendo orden incorrecto de paquetes, duplicación y ataques ejecutados que no fueron etiquetados correctamente— y analiza cómo las correcciones afectan a la evaluación de enfoques supervisados. Es un antecedente relevante porque conecta problemas de calidad del dataset con cambios en resultados de detección. Parte de su análisis, sin embargo, depende de información de captura que no está necesariamente presente en un CSV de features.

**Rosay et al. (2022), *Network Intrusion Detection: A Comprehensive Analysis of CIC-IDS2017*.** Analiza problemas de los flujos extraídos y propone el extractor LycoSTand, con el que genera LYCOS-IDS2017 a partir de los PCAP originales. Es útil para contextualizar que algunos problemas no están únicamente en los valores de las features, sino también en el proceso de extracción de flujos.

**Zoghi y Serpen (2021), *UNSW-NB15 Computer Security Dataset: Analysis through Visualization*.** Estudia, entre otros aspectos, desbalanceo y solapamiento entre clases en UNSW-NB15. Aporta ejemplos de propiedades estructurales que pueden ser detectadas o investigadas desde representaciones tabulares, aunque su interpretación como defecto requiere cautela.

**Sharafaldin et al. (2018), *Toward Generating a New Intrusion Detection Dataset and Intrusion Traffic Characterization*.** Es una referencia de construcción del dataset CICIDS2017. Sirve para entender el proceso de generación y la intención original del benchmark, algo importante cuando se intenta distinguir un patrón del tráfico de una consecuencia de la metodología de generación.

**Goldschmidt y Chudá (2025), *Network Intrusion Datasets: A Survey, Limitations, and Recommendations*.** Esta revisión posterior amplía el panorama de datasets NIDS y analiza 89 datasets mediante 13 propiedades. Es una actualización importante para la bibliografía final del paper: el estado del arte no debería limitarse a las referencias disponibles en la tesis de junio de 2026.

### 2.6. Dónde se sitúa ATLAS respecto a estos trabajos

| Trabajo / línea | Objeto principal | Método / aportación | Relación con ATLAS |
|---|---|---|---|
| Ring et al. | Datasets NIDS | Taxonomía y comparación de propiedades de datasets | Contexto de calidad y selección de benchmarks |
| Geirhos et al. | Comportamiento de modelos de ML | Marco conceptual de *shortcut learning* | Fundamento de por qué las regularidades no robustas importan |
| Jacobs et al. / Trustee | Modelo entrenado y sus decisiones | Extracción de árboles explicativos y *trust reports* | Enfoque complementario, centrado en el modelo |
| Flood et al. | Diseño de datasets NIDS | Auditoría manual más heurísticas de *data design smells* | Antecedente directo y referencia de evaluación |
| Lanvin et al. | CICIDS2017 y su proceso de captura/etiquetado | Análisis de errores y efecto en detección | Evidencia concreta de problemas de dataset |
| Rosay et al. | Extracción de flujos CICIDS2017 | Diagnóstico de problemas y extractor alternativo | Evidencia de defectos en la capa de extracción |
| Zoghi y Serpen | UNSW-NB15 | Análisis visual de desbalanceo y overlap | Contexto para señales estructurales |
| ATLAS | Dataset tabular de flujos NIDS | Investigación iterativa guiada por hipótesis, herramientas deterministas y agentes | Sistematiza la investigación y conserva trazabilidad de hipótesis y evidencia |

**La diferencia que debe quedar clara:** ATLAS no pretende volver a definir las seis familias de Flood ni sustituir la inspección de PCAP. Su objetivo es proporcionar una metodología extensible para explorar datos tabulares de flujos, formular hipótesis no codificadas únicamente como reglas fijas, seleccionar análisis, recoger evidencia y producir hallazgos rastreables que ayuden al investigador.

---

## 3. Encaje con SIGMETRICS: Measurement & Applied Modeling

### 3.1. Qué dice la convocatoria oficial

SIGMETRICS 2027 solicita investigación original sobre diseño, modelado, medición y análisis de rendimiento de sistemas informáticos. La convocatoria describe un buen trabajo, de forma general, como uno que:

- plantea un problema bien motivado en sistemas informáticos;
- propone una solución fundamentada mediante modelado, medición o análisis de rendimiento;
- valida empíricamente la solución mediante simulaciones o implementación.

El track **Measurement & Applied Modeling** contempla contribuciones empíricas o aplicadas que, entre otras posibilidades:

- extraen insights relevantes de datos reales o sintéticos mediante nuevas fuentes de datos, experimentos o análisis novedosos de datos existentes;
- proponen y aplican un nuevo modelo o herramienta de simulación para capturar fenómenos del mundo real;
- presentan metodologías generales de medición o simulación, o estudian un dominio o tecnología concreta y explican los datos obtenidos.

Los temas de interés incluyen *anomaly detection, problem diagnosis and troubleshooting*, medición y monitorización, diseño experimental, análisis estadístico, simulación, caracterización de workloads y benchmarking. La convocatoria también incluye reproducibilidad y replicabilidad como áreas de interés.

### 3.2. Cómo formular el encaje sin exagerarlo

El encaje más natural de ATLAS no es afirmar que el sistema mide el rendimiento de un NIDS en producción. ATLAS **audita la estructura y las propiedades de los datasets que se usan como infraestructura experimental para evaluar NIDS**.

La conexión con la comunidad SIGMETRICS debería ser explícita:

1. Los benchmarks son parte del proceso de medición y comparación de técnicas de detección.
2. Las propiedades del benchmark determinan qué fenómeno se está midiendo realmente y qué conclusiones pueden extraerse.
3. Los defectos, artefactos o shortcuts potenciales pueden afectar a la validez de una evaluación basada en esos datos.
4. Auditar el benchmark es una tarea de caracterización, diagnóstico y troubleshooting del material experimental.
5. ATLAS ofrece una metodología aplicada para hacer esa auditoría más sistemática, trazable y reproducible.

**No es necesario cambiar la contribución de ATLAS para convertirla en un paper de impacto de clasificadores.** Sí es necesario explicar con precisión por qué auditar datasets contribuye a la calidad de la medición y del benchmarking en NIDS.

### 3.3. Riesgo de encaje que debe resolverse en la introducción

Un revisor puede considerar que el trabajo es una herramienta de ciberseguridad o una aplicación de LLMs, y no una contribución relevante para *measurement and applied modeling*.

La introducción debe evitarlo explicando que:

- el objeto de evaluación son benchmarks usados para medir y comparar sistemas NIDS;
- el problema es el riesgo de que características del dataset desvirtúen qué está midiendo el experimento;
- la auditoría es una tarea de diagnóstico y caracterización del benchmark;
- la aportación no consiste solo en integrar agentes, sino en una metodología empíricamente evaluada para producir observaciones y evidencia trazables;
- la evaluación muestra qué propiedades son observables, con qué fiabilidad, coste y limitaciones.

La convocatoria emplea *soft tracking*: el track orienta la asignación de revisores, pero todos los trabajos se someten a los mismos criterios de aceptación y revisión. Por tanto, seleccionar Measurement & Applied Modeling no reduce el estándar de investigación.

### 3.4. Posicionamiento recomendado

**Tipo de paper:** metodología de medición/auditoría aplicada a un dominio concreto, implementada mediante una herramienta de investigación.

**Claim central propuesto:**

> We present and evaluate an evidence-driven, hypothesis-based framework for auditing tabular NIDS benchmark datasets. The framework combines deterministic data analysis with iterative agent-guided investigation to help researchers identify, investigate, and trace potential dataset design issues. We evaluate its ability to recover documented artefacts, the quality and reproducibility of its findings, the contribution of its architectural components, and the operational cost of conducting an audit.

**Contribución principal:** metodología de auditoría y su evaluación empírica.  
**Contribución de implementación:** framework ATLAS y sus mecanismos de investigación y trazabilidad.  
**Contribución empírica:** resultados sobre recuperación de artefactos documentados, comportamiento, coste, consistencia y generalización.

---

# PARTE II — Qué debe demostrar científicamente el paper

## 4. Las contribuciones que debería declarar

Recomiendo cuatro contribuciones claramente separadas:

### C1. Audit methodology

Una metodología para formular, priorizar e investigar hipótesis sobre propiedades potencialmente problemáticas de datasets NIDS. Debe ser comprensible independientemente de la implementación concreta de ATLAS.

### C2. Audit framework

Una arquitectura que implementa la metodología mediante extracción de metadatos, compresión semántica, generación y ranking de hipótesis, planificación, investigación con herramientas, agregación de evidencia, actualización de estado y generación de informes.

### C3. Reproducible evaluation protocol

Un protocolo para evaluar recuperación de problemas conocidos, validez y especificidad de findings, reproducibilidad entre ejecuciones, contribución de componentes y coste.

### C4. Empirical insights

Resultados sobre qué tipos de propiedades de datasets pueden investigarse desde datos tabulares de flujos, cuáles requieren información adicional, qué componentes aportan valor y cuáles son las limitaciones sistemáticas de la auditoría automatizada.

**Regla de oro:** cada contribución declarada en la introducción debe tener una sección y resultados concretos que la respalden.

## 5. Research Questions recomendadas

Las RQs de la tesis constituyen una buena base:

- **Thesis RQ1:** To what extent can artefacts reported in the literature be identified through an agent-based auditing process?
- **Thesis RQ2:** Can an LLM-based agent autonomously investigate NIDS benchmark datasets by generating hypotheses, selecting analytical tools, and interpreting evidence?
- **Thesis RQ3:** To what extent can the proposed auditing methodology generalize across different NIDS datasets and dataset structures?

Para un paper de investigación más exigente, las reformularía y ampliaría para evaluar no solo viabilidad, sino también calidad, comparación y contribución de la arquitectura:

| RQ | Pregunta propuesta | Evidencia necesaria |
|---|---|---|
| RQ1 — Recovery | Can ATLAS recover documented, in-scope design issues in NIDS benchmarks? | Catálogo de referencia definido antes de las runs; correspondencia exacta/parcial; separación de casos observables y fuera de alcance |
| RQ2 — Finding quality | How valid, specific, and evidence-supported are the findings produced by ATLAS? | Anotación independiente; evidencia cuantitativa; tasa de findings no sustentados; evaluación de especificidad |
| RQ3 — Architecture | What does the multi-stage, multi-agent architecture contribute compared with simpler alternatives? | Baselines, ablations y comparaciones con presupuestos comparables |
| RQ4 — Reproducibility | How stable are hypotheses, investigations, evidence, and final findings across repeated executions? | Repeticiones, métricas de consistencia, intervalos o distribuciones de variabilidad |
| RQ5 — Efficiency and transfer | What audit quality can ATLAS deliver under a given resource budget, and how does the method transfer to unseen datasets? | Latencia, coste, tokens, llamadas, coste por finding validado y datasets externos |

No es obligatorio incluir cinco RQs. Es preferible tener tres o cuatro que estén realmente respondidas a cinco RQs con resultados superficiales.

---

## 6. Rúbrica científica extensa de preparación

La convocatoria no publica ponderaciones ni una puntuación numérica. Las dimensiones siguientes son una herramienta interna de revisión basada en el tipo de contribución que SIGMETRICS declara buscar y en las objeciones previsibles para un paper como ATLAS.

### Dimensión 1 — Significance of the problem and venue fit

**Qué debe contener:** una justificación clara de que el problema es relevante para el diseño, medición, evaluación o benchmarking de sistemas informáticos.

Checks:

- [ ] P1. El problema de la fiabilidad de los benchmarks NIDS está definido con precisión.
- [ ] P2. Se explica quién utiliza estos datasets y para qué evaluaciones.
- [ ] P3. Se explica cómo las propiedades del benchmark pueden afectar a la interpretación de resultados experimentales.
- [ ] P4. Se justifica por qué las auditorías existentes no resuelven suficientemente el problema.
- [ ] P5. El vínculo con measurement, benchmarking, problem diagnosis o reproducibility aparece explícitamente en la introducción.
- [ ] P6. Se delimita el tipo de problemas que ATLAS puede observar.
- [ ] P7. El paper deja claro por qué el problema importa más allá de la implementación concreta.

**Preguntas de revisión:**

- Why is this problem important to the computer systems community?
- What is the consequence of not auditing these benchmarks?
- Why is an automated or semi-automated audit methodology needed?
- Is this primarily a cybersecurity application, or does it contribute to measurement and benchmarking methodology?

**Gate crítico:** explicar con rigor la relación entre propiedades del benchmark y validez de la medición. No es necesario afirmar que ATLAS cuantifica el impacto en todos los clasificadores, pero cualquier afirmación de impacto debe estar respaldada por experimentos o literatura correctamente citada.

### Dimensión 2 — Originality and contribution

**Qué debe contener:** una explicación inequívoca de qué aporta ATLAS frente a auditorías manuales, heurísticas especializadas, herramientas estadísticas y agentes analíticos más sencillos.

Checks:

- [ ] N1. La contribución principal puede resumirse en una o dos frases.
- [ ] N2. Se distingue qué es nuevo en la metodología, la arquitectura y la evaluación.
- [ ] N3. Se compara explícitamente con Flood et al. y otros métodos de auditoría relevantes.
- [ ] N4. Se compara con enfoques centrados en modelos como Trustee, explicando la diferencia de objeto y alcance.
- [ ] N5. Se explica por qué las heurísticas fijas no cubren la misma tarea de investigación.
- [ ] N6. Se justifica por qué una arquitectura por componentes puede aportar valor.
- [ ] N7. Se compara, cuando sea posible, con una solución de agente único con herramientas equivalentes.
- [ ] N8. Cada contribución anunciada está respaldada por evidencia en el paper.

**Pregunta decisiva:** si se eliminan del manuscrito los términos «LLM», «multi-agent» y «AI», ¿queda una metodología de auditoría original, reutilizable y empíricamente validada?

Si la respuesta es no, el trabajo corre el riesgo de parecer una integración de tecnología existente sin contribución científica suficiente.

### Dimensión 3 — Methodological foundation and problem formulation

**Qué debe contener:** una metodología científicamente definida, no solo una descripción del software.

Checks:

- [ ] M1. Se define qué significa auditar un benchmark NIDS.
- [ ] M2. Se define qué se entiende por *design smell*, artefacto potencial, propiedad estructural y señal legítima de comportamiento.
- [ ] M3. Se definen las unidades de análisis: dataset, partición, clase, flow, feature y subconjunto.
- [ ] M4. Se relacionan los fenómenos que se pretenden investigar con señales observables.
- [ ] M5. Se explica qué técnicas estadísticas se utilizan y por qué son adecuadas.
- [ ] M6. Se definen los límites de interpretación de cada señal.
- [ ] M7. Se explica cómo se generan, priorizan y seleccionan hipótesis.
- [ ] M8. Se define qué evidencia puede apoyar, debilitar o refutar una hipótesis.
- [ ] M9. Se explica cómo se consideran explicaciones alternativas.
- [ ] M10. Se distingue correlación, asociación, anomalía estadística y defecto de diseño.
- [ ] M11. Se definen los criterios para transformar observaciones en findings.
- [ ] M12. Se establecen las limitaciones de observabilidad de los datos tabulares.

La metodología debe permitir que otro investigador reproduzca conceptualmente el proceso incluso si utiliza otra implementación.

### Dimensión 4 — Technical soundness and system design

**Qué debe contener:** una arquitectura coherente con la metodología y descrita de manera verificable.

Para ATLAS, la descripción debería cubrir:

- Dataset/partition exploration.
- Metadata extraction.
- Semantic compression y state initialization.
- Hypothesis generation.
- Hypothesis ranking.
- Planning.
- Router y task allocation.
- Worker agents y ciclo ReAct.
- Herramientas deterministas.
- Hypothesis-level y round-level aggregation.
- State evolution.
- Critic feedback.
- Reporting y provenance.

Checks:

- [ ] T1. Hay un diagrama del pipeline completo.
- [ ] T2. Se especifican las responsabilidades de los componentes.
- [ ] T3. Se describen entradas, salidas, contratos e información disponible para cada etapa.
- [ ] T4. Se explica cómo se transmite y transforma la información.
- [ ] T5. Se explica qué información se comprime, retiene o descarta.
- [ ] T6. Se separan operaciones deterministas de decisiones dependientes del LLM.
- [ ] T7. Se documentan prompts, modelos, configuraciones y herramientas de manera suficiente.
- [ ] T8. Se explican mecanismos de estado, errores, retries y resultados incompletos.
- [ ] T9. Se explica cómo un finding puede rastrearse hasta su hipótesis, worker, herramientas y evidencia.
- [ ] T10. Se justifica la descomposición del sistema frente a una solución más simple.

No hace falta publicar todos los prompts en el cuerpo principal. Sí debe quedar claro qué función cumplen y cómo reproducir la configuración; los detalles extensos pueden ir a un apéndice o al repositorio de artefactos.

### Dimensión 5 — Experimental design

**Qué debe contener:** experimentos diseñados para responder a las RQs, con comparaciones justas y un protocolo explícito.

**Datasets**

- [ ] E1. Se identifica cada dataset y su versión exacta.
- [ ] E2. Se documentan procedencia, licencia, disponibilidad y hashes.
- [ ] E3. Se describen tamaño, features, tipos de variables, etiquetas y distribución de clases.
- [ ] E4. Se documentan limpieza, preprocesamiento, filtrado y downsampling.
- [ ] E5. Se explica la compatibilidad con el formato y schema de ATLAS.
- [ ] E6. Se separan datasets de desarrollo y datasets de evaluación externa.

**Reference catalogue / ground truth**

- [ ] E7. Se construye un catálogo explícito de artefactos documentados.
- [ ] E8. Cada elemento tiene fuente, descripción, dataset, clase/feature afectada y evidencia esperada.
- [ ] E9. El catálogo se fija antes de ejecutar la evaluación y no se proporciona a los agentes.
- [ ] E10. Se clasifica la observabilidad de cada artefacto según el acceso real de ATLAS.
- [ ] E11. Se explica que la literatura es una referencia parcial, no un ground truth exhaustivo.

**Baselines y protocolo**

- [ ] E12. Los baselines son adecuados para la pregunta evaluada.
- [ ] E13. Los presupuestos de herramientas, tokens y ejecuciones son comparables.
- [ ] E14. Se especifican modelo, versión, temperatura, parámetros y prompts.
- [ ] E15. Se documenta el número de repeticiones y su justificación.
- [ ] E16. Se definen las métricas antes del análisis.
- [ ] E17. Se documentan semillas, particiones y criterio de parada cuando proceda.
- [ ] E18. Se explica cómo se gestionan errores y ejecuciones fallidas.

### Dimensión 6 — Evaluation quality and statistical validity

**Qué debe contener:** evidencia de que los findings son válidos, específicos, reproducibles y no meras explicaciones plausibles generadas por el modelo.

**Evaluación de findings**

- [ ] V1. Los criterios de validez se definen antes de evaluar los outputs.
- [ ] V2. Los findings se clasifican al menos como válidos, potenciales/no concluyentes, observaciones estadísticas, redundantes, no sustentados o incorrectos.
- [ ] V3. Se evalúa la evidencia, no solo la redacción del finding.
- [ ] V4. Se comprueba que features, clases y subconjuntos están correctamente identificados.
- [ ] V5. Se distingue un hallazgo exacto de una coincidencia temática general.
- [ ] V6. Se registra la proporción de findings no sustentados.

**Evaluación independiente**

- [ ] V7. Idealmente, dos evaluadores independientes valoran una muestra o el conjunto de findings.
- [ ] V8. Existe una guía de anotación.
- [ ] V9. Se mide el acuerdo entre evaluadores cuando tenga sentido.
- [ ] V10. Existe un procedimiento para resolver desacuerdos.

**Análisis estadístico**

- [ ] V11. Las métricas se definen formalmente.
- [ ] V12. Se cuantifica la variabilidad entre runs.
- [ ] V13. Se informa de incertidumbre cuando corresponde.
- [ ] V14. Se evita interpretar significancia estadística como relevancia práctica automática.
- [ ] V15. Se evita generalizar a fenómenos no observables por ATLAS.

### Dimensión 7 — Empirical insights and scientific value

**Qué debe contener:** conocimiento aprendido sobre la auditoría de benchmarks NIDS, no solo un recuento de lo que produjo el software.

El paper debería explicar:

- Qué familias de propiedades son más observables desde features tabulares.
- Qué fenómenos suelen producir señales ambiguas.
- Qué tipos de hipótesis se investigan con éxito o fracasan.
- Qué información adicional (PCAP, logs, ground truth, metadata de captura) es necesaria para ciertos diagnósticos.
- Qué patrones son comunes y cuáles dependen del dataset o de la clase.
- Qué condiciones favorecen o limitan el proceso autónomo.
- Qué implicaciones tiene para investigadores que seleccionan y utilizan benchmarks.

Checks:

- [ ] I1. Los resultados responden a preguntas científicas explícitas.
- [ ] I2. Se sintetizan patrones, no solo findings individuales.
- [ ] I3. Se explican resultados positivos y negativos.
- [ ] I4. Se conectan los resultados con la literatura relevante.
- [ ] I5. Se separan recuperación de literatura y findings candidatos nuevos.
- [ ] I6. Las implicaciones están respaldadas por la evidencia presentada.
- [ ] I7. No se hacen claims de causalidad o de impacto downstream sin experimentos adecuados.

### Dimensión 8 — Component contribution and ablation studies

**Qué debe contener:** evidencia de qué aportan los componentes y si su complejidad está justificada.

Para cada componente importante hay que preguntar qué cambia al eliminarlo, sustituirlo o modificarlo:

| Componente | Experimento sugerido | Resultado que se debe medir |
|---|---|---|
| Metadata extraction | Metadatos completos frente a reducidos | Calidad y cobertura de hipótesis posteriores |
| Semantic compression | Compresión frente a contexto sin comprimir o alternativa | Pérdida de información, tokens y findings |
| Hypothesis generation | Estrategias/prompts alternativos | Relevancia, diversidad y recuperación de hipótesis |
| Hypothesis ranking | Ranking actual frente a baseline simple | Calidad de hipótesis investigadas y coste |
| Planning | Planificación frente a ejecución sin plan explícito | Calidad de investigaciones y uso de herramientas |
| Router | Routing actual frente a asignación fija/simple | Adecuación de tareas, latencia y errores |
| Worker agents | Número/modelo/estrategia alternativa | Evidencia, consistencia y coste |
| Aggregation | Agregador actual frente a regla simple | Findings perdidos, duplicados o alterados |
| State management | Estado persistente frente a contexto aislado | Consistencia y continuidad entre rondas |
| Critic feedback | Con y sin critic | Cobertura, refinamiento y coste adicional |
| Reporting | Pipeline completo frente a síntesis básica | Fidelidad entre evidencia e informe |

Checks:

- [ ] A1. Los componentes a estudiar se seleccionan por su importancia metodológica.
- [ ] A2. Se define claramente qué se modifica y qué permanece constante.
- [ ] A3. Se comparan configuraciones con presupuestos razonablemente equivalentes.
- [ ] A4. Se miden resultados de calidad, no solo métricas operativas.
- [ ] A5. Se mide el coste añadido por componente.
- [ ] A6. Se estudian interacciones relevantes cuando exista una hipótesis razonable.
- [ ] A7. Se evita atribuir causalidad basándose solo en trazas observacionales.

No hace falta hacer un factorial completo de todas las combinaciones. Sí hace falta justificar las ablations escogidas y reconocer qué interacciones quedan sin estudiar.

### Dimensión 9 — Robustness, generalisation and limitations

Checks:

- [ ] R1. Se prueba el sistema en datasets no utilizados durante el desarrollo.
- [ ] R2. Se evalúa al menos una variación relevante de schema o estructura.
- [ ] R3. Se estudia la estabilidad entre ejecuciones.
- [ ] R4. Se estudia sensibilidad a modelo/configuración o se declara claramente que no se ha estudiado.
- [ ] R5. Se identifican condiciones de fallo.
- [ ] R6. Se documentan limitaciones de datos tabulares y ausencia de PCAP.
- [ ] R7. Se distinguen ausencia de evidencia y evidencia de ausencia.
- [ ] R8. Se evita afirmar que la metodología es universal para cualquier dataset NIDS.
- [ ] R9. Se explican las amenazas a validez interna, externa, de constructo y de conclusión.

### Dimensión 10 — Reproducibility, artifacts and presentation

Checks:

- [ ] REP1. Se puede reconstruir el entorno de ejecución.
- [ ] REP2. Se publican o preservan código y versiones relevantes.
- [ ] REP3. Se registran versiones y hashes de datasets.
- [ ] REP4. Se guardan prompts, modelos, parámetros y configuraciones.
- [ ] REP5. Se conservan logs, outputs intermedios y provenance.
- [ ] REP6. Se pueden regenerar tablas y figuras principales.
- [ ] REP7. Se explican restricciones de acceso o redistribución de datos.
- [ ] REP8. Se declara qué artefactos se publicarán y dónde.
- [ ] REP9. Se declara el uso de IA generativa conforme a la convocatoria.
- [ ] REP10. Se cumple el anonimato, la originalidad y la política ética aplicable.

---

## 7. Escala interna de madurez (no oficial)

Puede utilizarse esta escala para revisar cada check:

| Nivel | Significado |
|---:|---|
| 0 | Ausente: no se aborda o no existe evidencia. |
| 1 | Débil: se afirma o describe, pero no se justifica suficientemente. |
| 2 | Sólido: está definido, justificado y respaldado por evidencia. |
| 3 | Convincente: tiene evidencia comparativa, validación independiente y análisis explícito de limitaciones. |

### Niveles mínimos internos que buscaría

| Dimensión | Nivel objetivo antes del envío |
|---|---:|
| 1. Significance and fit | 3 |
| 2. Originality and contribution | 3 |
| 3. Methodological foundation | 3 |
| 4. Technical soundness | 2–3 |
| 5. Experimental design | 3 |
| 6. Evaluation quality | 3 |
| 7. Empirical insights | 2–3 |
| 8. Component contribution | 2; 3 si la arquitectura multiagente es un claim central |
| 9. Robustness and generalisation | 2–3 |
| 10. Reproducibility and presentation | 2–3 |

**Regla de gate:** una puntuación alta en arquitectura, coste o presentación no compensa la ausencia de novedad, metodología o evaluación convincente. La puntuación no debe promediarse para ocultar una debilidad crítica.

---

# PARTE III — Paquete experimental recomendado para ATLAS

## 8. Experimento 1: Literature-recovery benchmark

**Objetivo:** comprobar si ATLAS recupera problemas documentados previamente, dentro de su ámbito de observación.

### 8.1. Catálogo de referencia

La tesis ya contiene un catálogo de 16 artefactos derivados de trabajos sobre CICIDS2017 y UNSW-NB15. Cada elemento tiene identificador, descripción, familia, tier de detectabilidad y fuente.

La tesis utiliza tres tiers:

- **Tier 1 — Directly detectable:** las características definitorias están representadas en features tabulares.
- **Tier 2 — Indirectly detectable:** el artefacto puede producir señales secundarias observables, aunque no sea posible reconstruir su causa raíz.
- **Tier 3 — Outside architectural scope:** requiere PCAP, validación externa de etiquetas, train/test overlap u otra información no disponible.

Esta separación es conceptualmente útil y debería conservarse si se justifica para cada artefacto. No se debe tratar como una taxonomía universal ni asumir que la clasificación de observabilidad de la tesis sigue siendo correcta sin revalidación.

### 8.2. Cómo evaluar cada artefacto

Clasificación recomendada:

- **Exact recovery:** ATLAS identifica esencialmente el mismo problema y la misma feature/clase/estructura con un nivel de especificidad comparable.
- **Partial recovery:** identifica el fenómeno general, pero no todos los detalles relevantes.
- **Related observation:** encuentra una señal relacionada, pero no se puede afirmar equivalencia.
- **Miss:** no recupera un artefacto que sí era observable y evaluable.
- **Not assessable / out of scope:** requiere información inaccesible o evidencia no disponible.

El denominador de recall no debe incluir sin más todos los elementos del catálogo. Debe limitarse a los artefactos considerados observables y evaluables para la configuración concreta de ATLAS. Informar por separado los tiers y justificar la clasificación.

### 8.3. Prevención de leakage del catálogo

- Definir el catálogo y los criterios antes de ejecutar.
- No incluir el catálogo en los prompts, contexto de los agentes ni archivos visibles durante las runs.
- Mantener la evaluación como post-hoc.
- Registrar la fecha y versión del catálogo.
- Separar los artefactos conocidos de los findings que no se corresponden con la literatura examinada.

## 9. Experimento 2: Independent finding validation

**Objetivo:** determinar si los findings generados son correctos y están suficientemente sustentados.

Propongo evaluar cada finding en varias dimensiones:

1. **Factual correctness:** ¿la observación cuantitativa es correcta y reproducible?
2. **Specificity:** ¿identifica correctamente dataset, clase, feature y subconjunto?
3. **Evidence sufficiency:** ¿los datos y pruebas aportados apoyan la afirmación?
4. **Interpretation validity:** ¿la interpretación evita saltar de una correlación a una explicación causal no demostrada?
5. **Design relevance:** ¿la observación es realmente relevante para la calidad/uso del benchmark?
6. **Actionability:** ¿un investigador puede comprobarla o investigar más a partir del informe?

Clases sugeridas:

- Finding válido y bien sustentado.
- Posible design smell que requiere información adicional.
- Observación estadística válida, pero sin demostrar un defecto de diseño.
- Finding redundante.
- Finding débil/no sustentado.
- Finding incorrecto o engañoso.

Idealmente, dos evaluadores con experiencia en NIDS/data analysis deberían revisar los findings de forma independiente con una guía de anotación. Si existe desacuerdo, documentar su resolución. No presentar la evaluación del propio desarrollador como ground truth independiente.

## 10. Experimento 3: Baseline comparison

El paper debe responder por qué ATLAS aporta algo frente a alternativas razonables.

### Baseline A — Heurísticas estadísticas existentes

Reproducir las heurísticas de Flood que sean aplicables a los mismos datos, especialmente aquellas relacionadas con:

- dependencia de features;
- diversidad de tráfico;
- repetición/tráfico colapsado;
- señales heurísticas de etiquetado, con las limitaciones de generalización indicadas por los propios autores.

No afirmar una comparación completa con Flood si no se reproduce la parte manual que requiere PCAP/contexto de dominio.

### Baseline B — Single-agent with tools

Un único agente con acceso al mismo conjunto de datos y a las mismas herramientas, con presupuesto de tokens/llamadas comparable. Esta comparación es esencial para averiguar si la arquitectura multiagente aporta valor frente a un agente más sencillo.

### Baseline C — Deterministic analysis pipeline

Un conjunto razonable de herramientas estadísticas ejecutadas de forma fija, donde sea posible. Sirve para separar el valor de los cálculos deterministas del valor de la investigación adaptativa.

### Baseline D — Ablated ATLAS

Versiones sin componentes seleccionados. Mantener el resto de parámetros lo más constante posible.

### Condiciones de comparación justa

- mismo dataset y partición;
- mismas columnas disponibles;
- mismas herramientas o equivalentes, si el objetivo es aislar arquitectura;
- presupuesto operativo comparable;
- mismo protocolo de evaluación;
- declarar diferencias de modelo/configuración;
- registrar coste y latencia de cada baseline.

No comparar ATLAS con clasificadores NIDS convencionales usando accuracy/F1 como si realizasen la misma tarea: son tareas distintas.

## 11. Experimento 4: Component ablations

La ablation debe responder qué cambia en calidad, estabilidad y coste cuando se elimina o sustituye una parte del sistema.

Prioridad de estudio sugerida:

1. Hypothesis generation.
2. Hypothesis ranking.
3. Planning.
4. Router/task allocation.
5. Worker investigation strategy.
6. Evidence aggregation.
7. Persistent state / cross-round memory.
8. Critic feedback.
9. Semantic compression.
10. Metadata extraction.

No todos tienen que evaluarse de una vez. Seleccionar los componentes más centrales para el claim del paper y explicar por qué.

Para cada ablation, informar:

- configuración base;
- modificación exacta;
- variables constantes;
- número de runs;
- calidad de los findings;
- recuperación de literatura;
- variabilidad;
- runtime, llamadas y coste;
- resultados de fallos o degradaciones.

**No atribuir causalidad a partir de logs observacionales.** Para decir que un componente causa una mejora, debe existir una comparación controlada que aisle razonablemente ese componente.

## 12. Experimento 5: Reproducibility and stability

Evaluar estabilidad en varios niveles:

- hipótesis iniciales;
- hipótesis seleccionadas;
- planes de investigación;
- elección de herramientas;
- evidencia generada;
- findings canonizados;
- conclusiones finales.

Métricas posibles:

- Jaccard o similitud semántica entre conjuntos de hipótesis/findings;
- frecuencia de recuperación de cada finding;
- proporción de findings recurrentes;
- variación en especificidad y calidad de evidencia;
- variación en runtime y coste.

Las métricas de la tesis —*Initial Hypothesis Consistency*, *Hypothesis Selection Consistency*, *Conservative Finding Reproducibility* y *Core Finding Reproducibility*— pueden servir de punto de partida, pero sus definiciones y denominadores deben explicarse cuidadosamente. Una métrica de consistencia puede ser alta aunque el sistema repita sistemáticamente un finding incorrecto; por tanto, debe cruzarse con calidad/validez.

La tesis informa de 15 runs agregadas, pero indica también que solo tres particiones se evaluaron con ejecuciones repetidas. Para el paper, convendría ampliar la repetición en los escenarios clave y justificar el número en función de la variabilidad observada y de la comparación que se pretende realizar.

## 13. Experimento 6: External dataset evaluation

Probar ATLAS en al menos un dataset que no haya influido en el desarrollo inicial. La elección debe tener en cuenta:

- disponibilidad de features tabulares;
- compatibilidad del schema;
- claridad de etiquetas y particiones;
- tamaño y coste de ejecución;
- documentación suficiente para interpretar findings;
- existencia de literatura de auditoría o posibilidad de validación independiente.

La generalización que interesa aquí es la transferencia de la metodología de investigación, no la generalización estadística de un clasificador.

Se debe registrar cualquier cambio de schema, mapping de columnas, tratamiento de tipos o ajuste de metadata. No describir una evaluación como «sin modificaciones» si ha requerido adaptaciones operativas importantes.

## 14. Experimento 7: Controlled perturbations (diferenciador opcional)

Introducir perturbaciones o artefactos controlados en copias de datasets podría permitir comprobar si ATLAS identifica señales conocidas bajo condiciones controladas.

Ejemplos posibles: duplicación controlada de flujos, concentración artificial de una feature por clase, reducción de diversidad, modificación controlada de distribución o correlación de una feature con la etiqueta.

Este experimento debe diseñarse cuidadosamente:

- documentar cómo se introduce la perturbación;
- variar intensidad y prevalencia;
- incluir controles sin perturbación;
- medir detección y falsos positivos;
- evitar presentar perturbaciones sintéticas como evidencia de que un dataset real tiene el mismo defecto;
- distinguir detección del patrón de diagnóstico de su causa.

Es un complemento de la recuperación de problemas documentados, no un sustituto de la evaluación sobre datasets reales.

## 15. Experimento 8: Cost-quality analysis

Medir el coste necesario para producir findings de determinada calidad.

Métricas:

- wall-clock runtime;
- tiempo por componente;
- número de model calls;
- tokens de entrada y salida;
- coste API estimado;
- tool calls;
- retries y errores;
- número de hipótesis generadas/seleccionadas/investigadas;
- número de findings válidos;
- coste por finding validado;
- tiempo/coste por artefacto de literatura recuperado.

No equiparar «más findings» con mejor rendimiento. La métrica útil debe relacionar coste con calidad, cobertura y fiabilidad.

---

# PARTE IV — Métricas que conviene definir

## 16. Métricas de recovery

Definir un catálogo de referencia con unidades evaluables y un subconjunto realmente observable. Informar por separado:

- exact recovery rate;
- partial recovery rate;
- related observations;
- miss rate entre los casos evaluables;
- out-of-scope / not-assessable count.

No utilizar una única cifra de recall que mezcle casos directos, indirectos y fuera de alcance. Si se calcula una métrica agregada, justificar ponderaciones y denominador.

## 17. Métricas de calidad de findings

- **Validated finding precision:** proporción de findings evaluados como válidos según los criterios definidos.
- **Unsupported finding rate:** proporción de findings sin evidencia suficiente.
- **Specificity score:** grado de precisión en dataset/partition, clase, feature y subconjunto.
- **Evidence sufficiency:** evaluación de si la evidencia permite reproducir/confirmar la observación.
- **Interpretation validity:** si la conclusión es proporcional a la evidencia.
- **Redundancy rate:** findings que repiten un mismo fenómeno sin aportar información adicional.

Si se usan escalas ordinales, documentar la rúbrica y la concordancia entre evaluadores.

## 18. Métricas de comportamiento y trazabilidad

Pueden reutilizarse o adaptarse las métricas ya definidas en la tesis:

- diversidad de herramientas;
- revisita de features;
- convergencia de investigación;
- estabilidad de hipótesis;
- cantidad de evidencia;
- evidencia por feature;
- número de familias de artefactos;
- completitud del historial;
- completitud de provenance;
- consistencia entre ejecuciones.

Estas métricas describen el proceso, pero no demuestran por sí mismas que los findings sean correctos. Deben interpretarse junto a la evaluación independiente de calidad.

## 19. Métricas de eficiencia

Informar al menos:

- runtime medio, desviación y rango;
- distribución de coste por run;
- model calls y tokens;
- tool calls y retries;
- coste total por dataset/partición;
- coste por finding validado;
- coste frente a recovery o calidad.

Siempre que sea posible, dar resultados por dataset/partición además de una media global. La media puede ocultar que los casos pequeños o fáciles dominan los resultados.

---

# PARTE V — Estructura del manuscrito

## 20. Estructura recomendada para un paper de 20 páginas técnicas

Esta es una distribución orientativa, no una plantilla oficial de SIGMETRICS.

| Sección | Páginas aproximadas | Contenido que debe quedar demostrado |
|---|---:|---|
| 1. Introduction | 1.5 | Problema, relevancia, research gap, propuesta, contribuciones y resultados principales |
| 2. Background and Related Work | 2.0 | Benchmarks NIDS, shortcut learning, Flood, Jacobs/Trustee, auditoría existente y agentes analíticos |
| 3. Problem Formulation and Audit Methodology | 2.0 | Definiciones, señales observables, criterio de evidencia, tiers y límites |
| 4. ATLAS Design and Implementation | 3.0 | Arquitectura, componentes, flujo de información, herramientas y trazabilidad |
| 5. Experimental Methodology | 2.0 | Datasets, baselines, métricas, repeticiones, catálogo y evaluación independiente |
| 6. Evaluation and Results | 5.0 | Recovery, validez, baselines, ablations, consistencia, generalización y coste |
| 7. Discussion | 1.5 | Insights, implicaciones para benchmarking y límites de la metodología |
| 8. Threats to Validity | 1.0 | Interna, externa, constructo y conclusiones |
| 9. Reproducibility / Artifact Availability | 0.5 | Disponibilidad y reproducción |
| 10. Conclusion | 0.5 | Qué se ha demostrado, qué no y contribución final |
| **Total** | **19** | Dejar margen para ajustar figuras/tablas |

Las referencias no cuentan dentro de las 20 páginas técnicas. La convocatoria permite apéndice sin límite formal, pero el cuerpo principal debe contener la novedad, los resultados y la evidencia esenciales. Los revisores no deben necesitar el apéndice para entender por qué el paper es valioso o para comprobar sus claims centrales.

## 21. Qué debe hacer cada sección

### 21.1. Introduction

Al terminar la primera sección, el revisor debería poder responder:

1. ¿Qué problema existe?
2. ¿Por qué importa para measurement/benchmarking?
3. ¿Qué limita a los métodos actuales?
4. ¿Qué propone ATLAS?
5. ¿Qué aporta de nuevo?
6. ¿Cómo se evalúa?
7. ¿Cuáles son los principales resultados cuantitativos y cualitativos?

La contribución no debe quedar escondida en la sección de arquitectura.

### 21.2. Background and Related Work

Organizar por problemas y enfoques, no como una lista de resúmenes:

- dataset construction and benchmark quality;
- shortcut learning / underspecification;
- manual and heuristic NIDS dataset auditing;
- model-centric trust/interpretability approaches;
- automated data-analysis and agentic systems;
- reproducibility and benchmarking.

El estado del arte debe decir qué cubre cada línea, qué no cubre y cómo se posiciona ATLAS. Actualizar bibliografía posterior a la tesis.

### 21.3. Problem Formulation and Audit Methodology

Definir el objeto de auditoría y formalizar el proceso. La metodología debe poder entenderse sin conocer los nombres de las clases o módulos de Python.

### 21.4. ATLAS Design

Explicar las decisiones arquitectónicas que son necesarias para entender el método. Usar un diagrama de arquitectura, un diagrama del flujo de información y una tabla compacta de responsabilidades. Los prompts completos y detalles extensos pueden ir a apéndice/artefactos.

### 21.5. Experimental Methodology

Describir las condiciones antes de enseñar los resultados. Especificar datasets, versiones, splits/partitions, baselines, métricas, modelos, configuraciones, presupuesto y reglas de anotación.

### 21.6. Evaluation and Results

Esta debe ser la sección con mayor peso. Responder las RQs con resultados, comparaciones y casos representativos. Incluir resultados positivos y negativos.

### 21.7. Discussion and Threats to Validity

Interpretar los resultados, delimitar dónde son aplicables y reconocer limitaciones. No presentar como universal un resultado obtenido con un número pequeño de datasets o una única familia de features.

---

# PARTE VI — Objeciones previsibles de revisores

## 22. Cinco objeciones que el paper debe estar preparado para responder

### Objeción 1 — “Why do we need ATLAS? Why not use existing statistical tools?”

**Riesgo:** el revisor considera que ATLAS agrupa correlaciones, distribuciones, prompts y agentes que podrían sustituirse por scripts.

**Respuesta basada en evidencia:** comparar con heurísticas y un pipeline determinista; demostrar qué valor añade la investigación adaptativa, la generación de hipótesis, la selección de análisis, la combinación de evidencia y la memoria del proceso.

### Objeción 2 — “How do you know that the findings are correct?”

**Riesgo:** un LLM produce explicaciones plausibles pero no necesariamente correctas.

**Respuesta basada en evidencia:** anotación independiente, evidencia cuantitativa reproducible, reglas de validación y una tasa explícita de findings no sustentados.

### Objeción 3 — “Are the results generalisable beyond CICIDS2017 and UNSW-NB15?”

**Riesgo:** la herramienta está ajustada a dos datasets.

**Respuesta basada en evidencia:** prueba externa en datasets no usados en desarrollo, documentación de requisitos de schema y reconocimiento explícito de los límites de generalización.

### Objeción 4 — “What does the multi-agent architecture actually contribute?”

**Riesgo:** el número de componentes añade complejidad sin mejorar los resultados.

**Respuesta basada en evidencia:** ablations controladas, comparación contra agente único y análisis coste-calidad. No inferir causalidad de la mera observación de logs.

### Objeción 5 — “Why is this a measurement contribution rather than a cybersecurity tool?”

**Riesgo:** el paper parece una aplicación de IA para ciberseguridad sin implicación metodológica para SIGMETRICS.

**Respuesta basada en evidencia:** presentar los datasets como benchmarks usados para medir sistemas NIDS y ATLAS como herramienta/metodología de diagnóstico y caracterización de la base experimental. Explicar cómo la validez del benchmark influye en la interpretación de la medición. No reclamar impacto en clasificación sin realizar la evaluación correspondiente.

---

# PARTE VII — Checklist de submission

## 23. Checklist compacta para el último control

### A. Scope and significance

- [ ] El problema está conectado explícitamente con medición y evaluación de sistemas.
- [ ] Se demuestra por qué los defectos de benchmarks pueden comprometer resultados experimentales.
- [ ] Se justifica la relevancia para una audiencia más amplia que NIDS/ciberseguridad.
- [ ] El alcance de ATLAS está delimitado.

### B. Original contribution

- [ ] La contribución principal se expresa en una frase clara.
- [ ] La novedad frente a Flood, Jacobs/Trustee y heurísticas se demuestra.
- [ ] Se separa metodología, arquitectura y evaluación.
- [ ] Se demuestra qué aporta la arquitectura frente a alternativas sencillas.
- [ ] Cada contribución anunciada tiene resultados que la respaldan.

### C. Scientific methodology

- [ ] El objeto de auditoría está definido.
- [ ] Los design smells y señales se operacionalizan.
- [ ] Se explica generación, ranking e investigación de hipótesis.
- [ ] Se definen criterios de evidencia e interpretación.
- [ ] Se distingue anomalía estadística de defecto de diseño.
- [ ] Se especifican límites de observabilidad.

### D. System design

- [ ] Arquitectura y flujo de información documentados.
- [ ] Contratos de entrada/salida claros.
- [ ] Decisiones de diseño justificadas.
- [ ] Modelos, prompts, herramientas y configuraciones documentados.
- [ ] Fallos, retries y resultados incompletos documentados.
- [ ] Findings rastreables hasta evidencia y operaciones.

### E. Experimental protocol

- [ ] Datasets y versiones identificados.
- [ ] Catálogo de referencia fijado antes de las runs.
- [ ] Baselines adecuados y comparables.
- [ ] Métricas, presupuestos y configuraciones definidos.
- [ ] Repeticiones justificadas.
- [ ] Evaluación fuera del entorno de desarrollo.

### F. Evaluation and evidence

- [ ] Findings validados con criterios independientes.
- [ ] Exact recovery, partial recovery, findings no sustentados y casos fuera de alcance separados.
- [ ] Calidad de evidencia medida.
- [ ] Variabilidad entre runs cuantificada.
- [ ] Análisis estadístico apropiado.
- [ ] Casos de éxito y fracaso explicados.

### G. Component contribution

- [ ] Ablations de componentes relevantes.
- [ ] Comparación con agente único o alternativa más sencilla.
- [ ] Efecto sobre calidad, estabilidad y coste.
- [ ] Interacciones importantes estudiadas o declaradas como futuras.
- [ ] Claims causales respaldados por experimentos controlados.

### H. Empirical insights

- [ ] Los resultados permiten aprender algo más general que el output de una herramienta.
- [ ] Se identifican familias más y menos observables.
- [ ] Se separa recuperación de literatura y descubrimientos candidatos.
- [ ] Las implicaciones están respaldadas por resultados.

### I. Robustness and limitations

- [ ] Estabilidad entre ejecuciones/configuraciones estudiada.
- [ ] Generalización a otros datasets evaluada.
- [ ] Condiciones de fallo identificadas.
- [ ] Limitaciones declaradas.
- [ ] No se generaliza más allá de la evidencia.

### J. Reproducibility and submission readiness

- [ ] Código, datos y artefactos reproducibles o sus restricciones documentadas.
- [ ] Logs, prompts, versiones y configuraciones preservados.
- [ ] Tablas y figuras regenerables.
- [ ] Declaración de reproducibilidad preparada.
- [ ] Uso de IA generativa declarado en Methods.
- [ ] Anonimato, originalidad, formato, ética y requisitos de revisión recíproca comprobados.

---

# PARTE VIII — Requisitos oficiales SIGMETRICS 2027

## 24. Formato y envío

Según el *Call for Papers* oficial de SIGMETRICS 2027:

- Publicación de los papers aceptados en *Proceedings of the ACM on Measurement and Analysis of Computing Systems* (POMACS).
- Máximo **20 páginas de contenido técnico**, incluyendo tablas y figuras.
- Referencias sin límite de páginas.
- Formato de una columna `acmsmall`.
- Para LaTeX, la convocatoria indica:

```latex
\documentclass[acmsmall, screen, review]{acmart}
```

- No se permite modificar márgenes, espaciado ni tamaños de fuente de la plantilla.
- Se permite un apéndice sin límite formal, pero las contribuciones y evidencia esenciales deben estar en el cuerpo principal.
- Envío electrónico mediante el sistema HotCRP que corresponda a la convocatoria.
- Track recomendado para este planteamiento: **Measurement & Applied Modeling**.
- El track funciona como *soft tracking*; no cambia los criterios de aceptación.

## 25. Fechas de Winter 2027

Todos los plazos son a las 23:59 AoE (*Anywhere on Earth*):

| Hito | Fecha |
|---|---|
| Registro de abstract | 4 de enero de 2027 |
| Entrega del paper | 11 de enero de 2027 |
| Notificación | 10 de marzo de 2027 |
| SIGMETRICS 2027 | 7–10 de junio de 2027, Atlanta |

La convocatoria ofrece tres resultados en primera revisión: *Accept with Shepherding*, *Reject* y *Resubmit*. Un trabajo aceptado pasa por shepherding para incorporar recomendaciones importantes de los revisores. Una decisión de *Resubmit* permite volver a enviar una revisión dentro de las siguientes convocatorias indicadas por SIGMETRICS; un rechazo impone un período de no reenvío de 12 meses.

## 26. Políticas oficiales adicionales

### Anonimato

SIGMETRICS utiliza revisión doble ciega. Hay que retirar nombres, afiliaciones y agradecimientos identificativos, así como referencias o expresiones que revelen la identidad de los autores. La convocatoria permite mantener el nombre de un sistema cuando sea importante para evaluarlo, pero se debe realizar un esfuerzo razonable de anonimización.

### Abstract y título

El título y el abstract deben ser sustantivos en el registro. No se aceptan placeholders después de la fecha límite de registro.

### Originalidad

Los trabajos deben presentar investigación original y no publicada previamente. La convocatoria permite ciertos extended abstracts previos de workshop si el envío incluye material sustancialmente nuevo y se siguen sus reglas de citación y explicación de diferencias.

### Reciprocal reviewing — Winter/Fall

Para los envíos de Fall/Winter 2027 se exige nominar a un coautor sénior para revisar otros trabajos, con excepciones específicas. El nominado debe tener experiencia equivalente o superior a Assistant Professor en performance modelling o un área relacionada y al menos dos publicaciones revisadas por pares en venues relacionados. La convocatoria contempla exenciones para envíos con un TPC member como coautor o sin coautor sénior. La falta de una nominación adecuada o el incumplimiento de las tareas de revisión puede provocar el rechazo.

### Reproducibilidad

La convocatoria exige declarar los esfuerzos para hacer reproducible el trabajo y qué datos, código y artefactos experimentales estarán disponibles cuando el paper sea aceptado. Para ATLAS conviene preparar un repositorio durable con código, versiones, prompts, modelos, configs, logs, scripts de evaluación y documentación de los datasets.

### Uso de IA generativa

La convocatoria permite herramientas generativas, pero exige que el trabajo refleje las contribuciones intelectuales reales de los autores, no contenga contenido plagiado, falseado o mal representado y sea responsabilidad de los autores en su totalidad. El uso de IA/LLMs debe declararse en Methods. Los autores son responsables de la exactitud de cualquier contenido generado.

### Ética

Si los experimentos involucran tráfico de red o datos de usuarios, debe comprobarse el cumplimiento de los principios éticos y de las políticas de la institución. La convocatoria menciona privacidad, consentimiento cuando proceda, minimización de riesgos y cumplimiento de los estándares institucionales aplicables.

### Publicación y acceso abierto

ACM opera bajo un modelo Open Access desde 2026. Para 2027 la convocatoria publica tarifas APC subvencionadas de 500 USD para miembros ACM/SIG y 750 USD para no miembros, cuando corresponda. Hay que comprobar si la institución está cubierta por ACM Open antes de asumir que habrá un coste.

---

# PARTE IX — Diagnóstico de partida basado en la tesis

## 27. Qué ya existe en la tesis y qué no se debe dar por terminado

La tesis contiene una base considerable para el paper:

- tres RQs sobre recuperación de artefactos de la literatura, investigación autónoma y generalización;
- principios metodológicos explícitos: investigación guiada por hipótesis, evidencia, refinamiento iterativo, descomposición jerárquica, trazabilidad y modularidad;
- una arquitectura con metadata extraction, semantic compression, hypothesis generation/ranking/planning, routing, workers ReAct, agregación, state evolution y critic feedback;
- un sistema de trazabilidad y artefactos de ejecución;
- evaluación de CICIDS2017 y UNSW-NB15;
- un catálogo de 16 artefactos de literatura con tres tiers de detectabilidad;
- métricas de comportamiento, evidencia, trazabilidad y consistencia;
- análisis de runtime y coste.

La tesis informa de 10 particiones evaluadas: ocho de CICIDS2017 y dos de UNSW-NB15. La configuración experimental descrita utiliza tres rondas, tres hipótesis investigadas por ronda y tres workers por hipótesis, lo que supone aproximadamente 27 investigaciones de worker por run. Se registraron 15 runs agregadas, con una media aproximada de 15,5 minutos por run, 128,4 tool calls, 180,1 bloques de evidencia y 5,3 findings por run.

En el catálogo de 16 artefactos, la tesis clasifica seis como Tier 1, cinco como Tier 2 y cinco como Tier 3. Informa de que los artefactos Tier 1 tuvieron detección en todos los casos (cuatro recuperaciones completas y dos parciales) y los Tier 2 también tuvieron al menos una recuperación parcial o completa (una completa y cuatro parciales). Los Tier 3 se consideraron fuera del alcance arquitectónico.

La tesis también reconoce amenazas importantes: el catálogo puede no ser exhaustivo, solo tres particiones tuvieron ejecuciones repetidas, la correspondencia con literatura fue evaluada manualmente por el investigador y las evaluaciones utilizaron una configuración concreta de modelos.

**Estos números son resultados de la tesis, no deben copiarse automáticamente como resultados del paper.** Antes del envío habrá que reconciliarlos con la versión actual de ATLAS, los dos runs más recientes y cualquier cambio en arquitectura, prompts, modelos, datasets, métricas o protocolo.

## 28. Qué falta para convertir la tesis en un paper competitivo

No basta con condensar 173 páginas en 20. Haría falta fortalecer el trabajo en los aspectos que una tesis de grado puede dejar abiertos:

1. **Novedad frente a baselines:** demostrar por qué la metodología aporta valor frente a heurísticas, análisis determinista y agente único.
2. **Validación independiente:** reducir la subjetividad de la evaluación de findings.
3. **Ablations:** medir la contribución de componentes y no solo describir su función.
4. **Robustez:** ampliar la evaluación de consistencia más allá de tres particiones repetidas.
5. **Generalización externa:** confirmar que la metodología se aplica a un dataset no usado en el desarrollo.
6. **Contribución científica:** extraer conclusiones sobre límites, utilidad y coste de la auditoría automatizada.
7. **Reproducibilidad de paper:** hacer que los artefactos publicados permitan comprobar los resultados centrales.
8. **Actualización del estado del arte:** incorporar trabajos y datasets publicados después de la tesis.

---

## 29. Correcciones bibliográficas que conviene resolver antes de escribir

La bibliografía de la tesis contiene al menos algunas inconsistencias que no deberían heredarse al paper:

1. La referencia [3] atribuye *Errors in the CICIDS2017 Dataset and the Significant Differences in Detection Performances It Makes* a «Guillaume Blanc et al.». La fuente bibliográfica localizada identifica como autores a **Maxime Lanvin, Pierre-François Gimenez, Yufei Han, Frédéric Majorczyk, Ludovic Mé y Éric Totel**, DOI `10.1007/978-3-031-31108-6_2`.
2. La referencia [13] atribuye *Network Intrusion Detection: A Comprehensive Analysis of CIC-IDS2017* a «Mathieu Lanvin et al.». La publicación localizada para ese título corresponde a **Arnaud Rosay, Eloïse Cheval, Florent Carlier y Pascal Leroux**, ICISSP 2022, DOI `10.5220/0010774000003120`.
3. La referencia [1] cita «Ahmet Acar et al., An Analysis of Shortcut Learning and Artefacts in Benchmark Network Intrusion Detection Datasets» con un venue genérico («Proceedings / Journal Reference»). No he podido identificar de forma fiable una publicación con esos metadatos exactos. Hay que localizar el DOI o la versión correcta antes de citarla, o eliminar/corregir la entrada.
4. Jacobs et al. sí aparece identificable como *AI/ML for Network Security: The Emperor Has No Clothes*, CCS 2022, DOI `10.1145/3548606.3560609`.

Estas correcciones no alteran el problema científico, pero una bibliografía imprecisa resta credibilidad y puede generar dudas sobre la revisión de literatura.

---

# PARTE X — Recomendación final

## 30. La historia científica que recomendaría defender

La historia de ATLAS para SIGMETRICS debería ser:

1. Los benchmarks NIDS son infraestructura experimental esencial para evaluar y comparar detectores.
2. Sus propiedades dependen de decisiones de generación, captura, extracción y etiquetado que pueden introducir señales no representativas.
3. La literatura ya ha mostrado problemas relevantes, pero su investigación requiere análisis especializado y a menudo combina heurísticas CSV con inspección de PCAP, conocimiento del dominio y comprobaciones manuales.
4. La auditoría es una tarea exploratoria: no todos los problemas están definidos de antemano y una anomalía estadística no es automáticamente un defecto.
5. ATLAS formaliza esa tarea como investigación iterativa guiada por hipótesis, combina análisis determinista y razonamiento asistido por herramientas, y conserva trazabilidad de las decisiones y evidencias.
6. El paper evalúa no solo si ATLAS recupera problemas documentados, sino la calidad de sus findings, la estabilidad, el valor de los componentes, la generalización y el coste.
7. El trabajo delimita de forma explícita qué tipos de artefactos no son observables sin PCAP, logs o ground truth externo.

## 31. Mi recomendación de prioridad

Antes de escribir el manuscrito final, completaría en este orden:

1. **Auditoría del comportamiento real:** reconstruir las dos últimas runs de ATLAS componente por componente, con prompts, inputs, outputs, herramientas y flujo de información.
2. **Cerrar el claim:** especificar qué ofrece la metodología que no ofrecen una auditoría manual, un set de heurísticas o un single agent.
3. **Fijar evaluación:** actualizar el catálogo de literatura, definir criterios de anotación y baselines.
4. **Ejecutar validación:** recovery, evaluación independiente, ablations, repeticiones y dataset externo.
5. **Analizar coste-calidad:** conectar recursos consumidos con findings validados, no simplemente con el número de outputs.
6. **Preparar artefactos:** código, prompts, logs, configuraciones, versiones, datasets y scripts de reproducción.
7. **Escribir el paper:** solo después de disponer de la evidencia, con Results como sección central.

**Conclusión:** ATLAS no necesita descubrir un nuevo *design smell* para ser una contribución interesante. Tiene que demostrar que aporta una metodología original, útil y reproducible para investigar de forma sistemática problemas potenciales de benchmarks NIDS. La herramienta es el vehículo; la contribución científica es el método y la evidencia de qué puede hacer, bajo qué condiciones, con qué fiabilidad y a qué coste.

---

# Referencias principales

## Tesis y literatura de contexto

1. **Andreu Lomas, P.** (2026). *Identifying Design Flaws in Network Intrusion Detection Datasets with Agent-based Analysis*. Bachelor’s Degree Thesis, Universitat Politècnica de Catalunya. Fuente principal de contexto de ATLAS.
2. **Flood, R., Engelen, G., Aspinall, D., & Desmet, L.** (2024). “Bad Design Smells in Benchmark NIDS Datasets.” *2024 IEEE European Symposium on Security and Privacy (EuroS&P)*, 658–675. DOI: [10.1109/EuroSP60621.2024.00042](https://doi.org/10.1109/EuroSP60621.2024.00042). [PDF](https://distrinet.cs.kuleuven.be/news/bad_smells_euros_p_template-4.pdf/%40%40download/file/Bad_Smells_EuroS_P_Template-4.pdf).
3. **Jacobs, A. S., Beltiukov, R., Willinger, W., Ferreira, R. A., Gupta, A., & Granville, L. Z.** (2022). “AI/ML for Network Security: The Emperor Has No Clothes.” *Proceedings of the 2022 ACM SIGSAC Conference on Computer and Communications Security (CCS ’22)*, 1537–1551. DOI: [10.1145/3548606.3560609](https://doi.org/10.1145/3548606.3560609).
4. **Geirhos, R., Jacobsen, J.-H., Michaelis, C., et al.** (2020). “Shortcut Learning in Deep Neural Networks.” *Nature Machine Intelligence*, 2, 665–673. DOI: [10.1038/s42256-020-00257-z](https://doi.org/10.1038/s42256-020-00257-z).
5. **Ring, M., Wunderlich, S., Scheuring, D., Landes, D., & Hotho, A.** (2019). “A Survey of Network-Based Intrusion Detection Data Sets.” *Computers & Security*, 86, 147–167. DOI: [10.1016/j.cose.2019.06.005](https://doi.org/10.1016/j.cose.2019.06.005).
6. **Lanvin, M., Gimenez, P.-F., Han, Y., Majorczyk, F., Mé, L., & Totel, É.** (2023; conference CRiSIS 2022). “Errors in the CICIDS2017 Dataset and the Significant Differences in Detection Performances It Makes.” *Lecture Notes in Computer Science*, 13857, 18–33. DOI: [10.1007/978-3-031-31108-6_2](https://doi.org/10.1007/978-3-031-31108-6_2).
7. **Rosay, A., Cheval, E., Carlier, F., & Leroux, P.** (2022). “Network Intrusion Detection: A Comprehensive Analysis of CIC-IDS2017.” *Proceedings of the 8th International Conference on Information Systems Security and Privacy (ICISSP)*, 25–36. DOI: [10.5220/0010774000003120](https://doi.org/10.5220/0010774000003120).
8. **Zoghi, Z., & Serpen, G.** (2021). “UNSW-NB15 Computer Security Dataset: Analysis through Visualization.” DOI: [10.1002/spy2.331](https://doi.org/10.1002/spy2.331).
9. **Sharafaldin, I., Habibi Lashkari, A., & Ghorbani, A. A.** (2018). “Toward Generating a New Intrusion Detection Dataset and Intrusion Traffic Characterization.” *Proceedings of the 4th International Conference on Information Systems Security and Privacy*, 108–116. DOI: [10.5220/0006639801080116](https://doi.org/10.5220/0006639801080116).
10. **Goldschmidt, P., & Chudá, D.** (2025). “Network Intrusion Datasets: A Survey, Limitations, and Recommendations.” *Computers & Security*, 156, 104510. DOI: [10.1016/j.cose.2025.104510](https://doi.org/10.1016/j.cose.2025.104510).

## SIGMETRICS 2027 — documentación oficial

11. **ACM SIGMETRICS.** *SIGMETRICS 2027 Call for Papers*. [Página oficial](https://www.sigmetrics.org/sigmetrics2027/call_for_papers.html).
12. **ACM SIGMETRICS.** *SIGMETRICS 2027 Conference Website and Important Dates*. [Página oficial](https://www.sigmetrics.org/sigmetrics2027/).

---

## Nota de uso

Este documento es una guía interna de preparación. Las normas, fechas y políticas deben volver a comprobarse en la página oficial antes de registrar o enviar el paper, por si la organización publica actualizaciones.
