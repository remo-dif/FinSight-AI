# FinSight AI — Tornare al caso giusto dopo averne letto il dettaglio

Un test su WebKit ha fatto emergere un problema preciso: quando chiudevo il pannello laterale, il focus non tornava al pulsante che l’aveva aperto. Mi aspettavo di poter premere Tab e proseguire da lì. Quell’episodio mi ha dato un criterio concreto per il flusso dei casi di FinSight AI: quando l’analista chiude un pannello o torna dal dettaglio alla coda, deve poter riprendere dal punto da cui era partito.

## Il problema

FinSight AI è un workspace per investigazioni su frodi. Un analista apre un caso dalla coda, consulta le evidenze e torna all’elenco per proseguire il triage. Su uno schermo stretto, coda e dettaglio si alternano. Se tornando indietro si ripristina soltanto la vista, il focus può restare su un elemento scomparso o ripartire dall’inizio. In una coda lunga, questo significa cercare di nuovo il caso prima di poter passare al successivo.

## Le scelte tecniche

Nel workspace React, l’URL identifica il caso selezionato. All’apertura, il focus va al titolo del dettaglio. Il tasto Indietro del browser riallinea la selezione alla cronologia. Per tornare alla coda, il workspace conserva l’identificativo del caso e la posizione di scorrimento. Se il pulsante del caso è ancora presente, gli restituisce il focus e ripristina lo scroll. Se il pulsante non è più disponibile, usa il titolo della coda come punto di riferimento.

Ho separato focus e scroll perché il browser può scorrere automaticamente quando un elemento riceve il focus. Con `focus({ preventScroll: true })` l’interfaccia può prima ripristinare la posizione e poi correggerla solo se il pulsante è fuori vista o coperto dall’intestazione. Per correggere la regressione in WebKit, ho fatto salvare al componente il riferimento al pulsante nel momento in cui viene attivato. Dopo il montaggio del pannello, `document.activeElement` può già indicare un elemento al suo interno. Alla chiusura, il componente usa il riferimento salvato per restituire il focus al pulsante giusto.

## Cosa ho verificato e cosa rifarei

I test Playwright nei profili mobili controllano che il titolo riceva il focus all’apertura e che il pulsante del caso torni attivo sia usando la cronologia sia usando il comando di ritorno alla coda. La verifica automatizzata copre anche il nome accessibile, il contenimento e il ritorno del focus dei pannelli, oltre alla visibilità dell’indicatore da tastiera. Il compromesso è mantenere stato esplicito per coordinare cronologia, focus e scroll. Oggi proverei prima il flusso con tastiera e screen reader: aprirei e chiuderei il pannello, poi tornerei dal dettaglio alla coda per verificare dove riprende la navigazione e cosa viene annunciato. Userei poi il test automatico per proteggere il comportamento atteso dalle regressioni.

- **Screen reader:** ripetere apertura, ritorno alla coda e chiusura dei pannelli con NVDA e VoiceOver. Annotare cosa viene annunciato e dove si trova il focus dopo ogni passaggio.
- **Zoom nativo al 200%:** verificare che il pulsante recuperato resti visibile, che l’intestazione non copra il focus e che la coda si possa scorrere da tastiera.
- **Contrasto della coda:** controllare a vista le quattro celle che axe ha lasciato da verificare nello stato iniziale, oltre alle celle che emergono dopo lo scorrimento. Registrare l’esito nello stato normale e selezionato.

Queste verifiche manuali sono ancora aperte. Le evidenze pubblicate riguardano il comportamento testato e i risultati automatici documentati. [Report di verifica](32-issue-14-accessibility-verification.md) · [Test del flusso dei casi](../frontend/tests/e2e/accessibility/case-decision-hierarchy.spec.ts)
