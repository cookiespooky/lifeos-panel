---
type: page
title: Документы
order: 30
---

%%
Правила страницы. Документы сделок (заметки `type: document`) и шаблоны, по которым они собираются. Собрать документ —
словами в чате: «собери счёт по сделке …» — модель заполняет заметку документа и собирает PDF командой `lifeos docgen`
(навык `document`); новый шаблон из готового образца — навык `doc-template`.
%%

```lifeos-view
view: notes
title: Документы
type: document
limit: 60
```

```lifeos-view
view: notes
title: Шаблоны
in: templates/documents
```
