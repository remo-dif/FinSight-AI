# FinSight AI — Tornare al caso giusto dopo averne letto il dettaglio

FinSight AI è un workspace per investigazioni su frodi. Un analista apre un caso dalla coda, consulta le evidenze e torna all’elenco per proseguire il triage. Il dettaglio che ho voluto rendere affidabile è quel ritorno: chi naviga da tastiera deve poter riprendere dal caso appena esaminato.

## Il problema

Su uno schermo stretto, coda e dettaglio si alternano. Aprire il caso cambia quindi anche il punto da cui si naviga. Se tornando indietro si ripristina soltanto la vista, il focus può restare su un elemento scomparso o ripartire dall’inizio. In una coda lunga, questo significa cercare di nuovo il caso prima di poter passare al successivo. Lo stesso problema si presenta quando si chiude un pannello laterale e il comando che lo ha aperto perde il focus.

## Le scelte tecniche

Nel workspace React, l’URL identifica il caso selezionato. All’apertura, il focus va al titolo del dettaglio. Il tasto Indietro del browser riallinea la selezione alla cronologia. Per tornare alla coda, il workspace conserva l’identificativo del caso e la posizione di scorrimento. Se il pulsante del caso è ancora presente, gli restituisce il focus e ripristina lo scroll. Se il pulsante non è più disponibile, usa il titolo della coda come punto di riferimento.

Ho separato focus e scroll perché il browser può scorrere automaticamente quando un elemento riceve il focus. Con `focus({ preventScroll: true })` l’interfaccia può prima ripristinare la posizione e poi correggerla solo se il pulsante è fuori vista o coperto dall’intestazione. Nei pannelli laterali, invece, il componente conserva il riferimento al comando che li ha aperti al momento dell’attivazione. Una regressione rilevata in WebKit ha mostrato perché quel momento conta: dopo il montaggio del pannello, `document.activeElement` può già indicare un elemento al suo interno.

## Cosa ho verificato e cosa rifarei

I test Playwright nei profili mobili controllano che il titolo riceva il focus all’apertura e che il pulsante del caso torni attivo sia usando la cronologia sia usando il comando di ritorno alla coda. La verifica automatizzata copre anche il nome accessibile, il contenimento e il ritorno del focus dei pannelli, oltre alla visibilità dell’indicatore da tastiera. Il compromesso è mantenere un po’ di stato esplicito per coordinare cronologia, focus e scroll. Se rifacessi questo intervento, affiancherei prima ai test automatici una sessione manuale con tecnologie assistive.

- **Screen reader:** ripetere apertura, ritorno alla coda e chiusura dei pannelli con NVDA e VoiceOver. Annotare cosa viene annunciato e dove si trova il focus dopo ogni passaggio.
- **Zoom nativo al 200%:** verificare che il pulsante recuperato resti visibile, che l’intestazione non copra il focus e che la coda si possa scorrere da tastiera.
- **Contrasto della coda:** controllare a vista le quattro celle che axe ha lasciato da verificare nello stato iniziale, oltre alle celle che emergono dopo lo scorrimento. Registrare l’esito nello stato normale e selezionato.

Queste verifiche manuali sono ancora aperte. Le evidenze pubblicate riguardano il comportamento testato e i risultati automatici documentati. [Report di verifica](32-issue-14-accessibility-verification.md) · [Test del flusso dei casi](../frontend/tests/e2e/accessibility/case-decision-hierarchy.spec.ts)
