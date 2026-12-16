# Receipts

Part of what `CLAUDE.md` says before changing code. A rule that changes changes here, in the same change as the code. Desiderata 5.19 has the product decision; this file has the contract the import depends on.

- **The arithmetic runs before any write, and a receipt that does not add up leaves nothing behind.** `core/receipts.validation_problem` sums `line_total` plus every discount on every item and compares it with `subtotal`, tolerance one cent. The router calls it before opening `record_receipt`, so a 422 is not "written and then rolled back": nothing was written. The answer carries the two figures and the difference, because the person who shot the photo has to know which number to correct.
- **The subtotal is net of the discounts, and a discount is a negative row under its line.** `receipt_item.line_total` is what the line cost *before* the `SCONTO` printed under it; `receipt_discount.amount` is negative and hangs on the item above, which is where the paper puts it. `saved` in the payload is the sum of those rows, positive, so the saving is a figure a person reads rather than a sign to interpret. A positive discount amount is refused (422): it is a misread line, not a discount.
- **The descriptions are stored verbatim.** `raw_description` is what the paper printed, sigla included, because expanding `LATTE PS 1L` into "latte parzialmente scremato" at import time would destroy the evidence the alias table learns from. `product_alias` holds the translation, one row per printed text.
- **An alias compares without case or surrounding blanks, and one product collects several sigle.** `product_alias.key` is the description trimmed and lower-cased (`_alias_key`), so `IPERCOOP` and `Ipercoop` are one alias; `product.name` is looked up case-insensitively too, and the first spelling is kept — a second alias written as `latte` lands on the product `Latte` instead of splitting the totals in two. Writing an existing sigla again updates its product. The category must already exist: creating one from a typo would file the spending under a category nobody asked for.
- **The receipt's duplicate key is shop, moment and subtotal, and the moment includes the hour.** `receipt_duplicate` compares `lower(trim(store_name))`, `purchased_at IS ?` and the subtotal text. `IS` and not `=` because a receipt whose moment could not be read has `purchased_at` NULL, and only another undated receipt of the same shop and amount is a duplicate then — with `=`, two undated receipts would never match. Two receipts of the same amount from one shop on one day are two receipts, and the hour is what tells them apart. There is no unique index behind this: the check is code, in a single-user local ledger, and the honest place for it is where the 409 is raised.
- **A payment links only when the amount and the day leave one candidate.** `receipt_payment_candidates` filters on outflow, the window `MATCH_BEFORE_DAYS`/`MATCH_AFTER_DAYS` (2 and 2), excludes both legs of a transfer pair, and excludes movements another receipt already claimed. `record_receipt` writes `transaction_id` only when exactly one candidate is left; two or more come back in the answer and stay a person's choice. Nothing is guessed from the shop's name in the movement description: with a card the description is the shop, but a receipt and a movement of the same amount in the same window are not necessarily the same purchase, and a wrong link is silent.
- **`match` is derived, and on a read it is recomputed.** `GET /api/receipts/{id}` looks the candidates up again rather than remembering what the write found, so `candidate` (exactly one, unlinked — the movement arrived after the receipt) and `none` are answers about *now*. That is the status the import reports; it is not a stored decision. `linked` and `undated` come from the row itself.
- **The validated body is the import's own shape, in euro.** Amounts arrive as JSON numbers and go through `core/receipts.euro`, which refuses a third decimal rather than rounding it: a printed figure has two, so a third means the extraction read something else. Quantity is text in the table like every amount. `datetime` is `YYYY-MM-DDTHH:MM` as printed, and a value that does not parse is refused at the door instead of being stored as a string no window can use.
- **Paperless owns the photo; the ledger keeps its id.** `paperless_document_id` is nullable because the receipt is a fact about the shopping and the archive is a separate step; the import writes the document first and sends its id here. Nothing in the ledger reads Paperless to render a receipt.
- **La lista dei documenti è una, e si chiama Documenti.** `GET /api/paperwork` (`services/paperwork.py`) unisce gli scontrini del ledger ai documenti di Paperless in un ordine solo, il più recente prima, e ogni riga dice di che tipo è: la riga di uno scontrino porta `receipt_id` e il movimento che l'ha pagata, quella di un documento di Paperless il `paperless_id`. Le due fonti paginano ognuna per conto suo, quindi la pagina si compone chiedendo a ciascuna le prime `offset + limit` righe (non oltre `MAX_FETCH`), unendole e tagliando: è il costo di una lista che attraversa due archivi, e su un archivio personale resta una richiesta per fonte. Senza Paperless la lista risponde lo stesso con i soli scontrini, e lo dice (`configured: false`). Le righe di uno scontrino si aprono dalla riga (`GET /api/receipts/{id}`) e sono in sola lettura.
- **La spesa per prodotto conta il carrello, non la spesa alimentare (5.20).** `services/receipt_items.overview` legge le righe dei soli scontrini importati nella finestra, le somma in `Decimal` (gli importi sono testo al centesimo: una somma in virgola mobile sbaglia l'ultimo centesimo su centinaia di righe) e produce spesa netta, pezzi, prezzo unitario e variazione. Il prezzo unitario è `spesa / pezzi`, ed è l'unico confrontabile fra due spese; **la variazione confronta il periodo precedente della stessa lunghezza** e resta vuota quando là il prodotto non c'era — un `+100%` perché prima non lo compravi è un numero vero e una bugia. Le righe senza alias (`product_id NULL`) finiscono sotto «Senza prodotto», contate nella spesa e dichiarate a parte: sono la misura del lavoro di alias che manca, non un errore. La finestra è un numero di mesi interi fino a oggi (`months=0` è tutto) e la risposta la dichiara in chiaro in `period.text`: la schermata mostra quella frase accanto ai numeri. Con `months=0` la frase è «tutti gli scontrini importati, fino al …»: la data interna del «tutto» è il 1970, e stamparla direbbe che sono stati letti cinquant'anni di scontrini che non esistono.
- **La schermata nasconde i selettori, non il contratto (5.20).** `ReceiptItems.tsx` tiene finestra,
  ricerca e categoria dietro il pulsante *Filtri* (`aria-expanded`, pannello montato solo da aperto), e
  conta come filtro solo ciò che si scosta dalla finestra di base: dodici mesi è il default, non una
  scelta. La finestra letta però resta a schermo anche a filtri chiusi — un comando che nasconde il
  periodo letto rende i numeri non verificabili — e la spiegazione (prezzo unitario, variazione,
  «è il carrello») sta in un `<details>` *Come leggo questi numeri*. La parola «alias» non compare
  nella lista: la riga dice *Senza prodotto* e il perché («la sigla stampata non ha ancora un alias»),
  perché chi legge uno scontrino non sa cosa sia un alias.
- **Un nome si corregge con `PATCH /api/receipt-products/{id}`, non con un'unione (5.20).**
  `ledger.receipts.rename_product` tocca solo `product.name`: la sigla stampata resta la prova di
  cosa ha letto l'OCR, e le righe già importate portano `product_id`, quindi non si muovono e il
  nome nuovo le raggiunge da solo — è il contrario di `merge_products`, che sposta righe e alias e
  cancella un prodotto (irreversibile). Il nome è unico senza badare alle maiuscole: rinominare su
  un nome che esiste è un 422 con la frase che dice cosa fare («due nomi uguali sono un'unione»),
  non una fusione silenziosa. La scheda scrive il nome nella stessa `details` che chiude la lista,
  quindi rinominare non aggiunge un altro comando alla schermata.
- **Uno scontrino si cancella, il movimento no (5.19).** `ledger.receipts.delete_receipt` toglie la
  riga di `receipt`, e le righe e gli sconti se ne vanno per cascata (`receipt_item`,
  `receipt_discount` hanno `ON DELETE CASCADE`, e `connect` accende `PRAGMA foreign_keys`): non
  serve cancellare a mano, e un delete fatto a mano lascerebbe righe orfane. Il movimento pagato
  resta nel ledger — cancellare la carta non cancella la spesa — e la foto resta in Paperless; la
  riga però esce anche da *Documenti*, perché quella lista prende gli scontrini dal ledger e non da
  Paperless (`INVOICE_TYPES` non comprende `Scontrino`): il documento si ritrova solo cercandolo in
  Paperless, e il movimento resta senza collegamento. È la cosa da dire all'utente prima che la scopra. La chiave del doppione (negozio, momento, subtotale) è calcolata dalle righe,
  quindi dopo la cancellazione lo stesso scontrino si può reimportare: è la via per rifare un import
  letto male.
- **La scheda di un prodotto legge la stessa finestra e la stessa aritmetica della riga (5.20).**
  `services/receipt_items.product_card` chiama `_readings` e `_payload` come la lista, quindi non può
  dire un numero diverso da quello da cui si è aperta; in più restituisce `purchases` (data, negozio,
  `raw_description` come la stampa il foglio, pezzi, prezzo al pezzo, riga netta degli sconti),
  paginati, e `similar`. La riga e l'alias portano `product_id` — è la chiave con cui si apre la
  scheda, e `None` è «Senza prodotto». `GET /api/receipt-products?product_id=&months=&offset=`;
  `product_id` assente significa le righe che nessun alias spiega.
- **I doppioni si sospettano, non si uniscono.** `core.receipts.canonical_sigla` riduce una sigla a
  minuscole, spazi singoli, niente punteggiatura e i confondibili uguali (0/O, 1/l/I, 2/Z, 5/S, 8/B);
  `sigla_similarity` è `SequenceMatcher` sulla forma canonica e la soglia è `SIMILAR_SIGLA = 0.82`.
  La chiave dell'alias **resta** il testo trim+maiuscole/minuscole esatto: la forma canonica serve
  solo a proporre. Due azioni, entrambe a mano: `POST /api/receipt-products/merge` (sposta alias
  **e** `receipt_item.product_id`, poi cancella il prodotto vuoto) e
  `POST /api/receipt-products/{id}/sigle` (scrive l'alias e ripunta le righe con quella sigla). Il
  secondo chiude un difetto vero: `receipt_item.product_id` si scrive all'import, quindi senza il
  ripuntamento un alias creato dopo lasciava lo storico su «Senza prodotto».
- **Il prezzo di un prodotto si disegna, e i mesi che mancano non sono zeri.** Ogni riga porta
  `months` (spesa, pezzi, prezzo unitario per mese) con i soli mesi in cui il prodotto è stato
  comprato: `ProductPriceChart` in `web/src/components/Charts.tsx` la disegna con assi e tooltip, e
  la nota dice che un mese senza scontrino non è un prezzo a zero. La sparkline della riga chiusa è
  la stessa serie senza assi: due letture della stessa cosa, non due calcoli.
- **I negozi si confrontano solo su un prodotto comprato in due (5.22).** `services/shop_compare.compare` legge le stesse righe di `receipt_items` e le divide per negozio: la spesa di un negozio è la somma delle sue righe al netto degli sconti, e già questo è il carrello (i negozi senza scontrino non esistono). Il confronto nasce solo dove ci sono due prezzi: un prodotto comprato in un negozio solo sta nei suoi totali ma non in un confronto, e il prezzo è quello al pezzo della 5.20 (`spesa / pezzi`), perché due formati diversi non si paragonano. L'indice di un negozio è la media, sui prodotti in comune, di `prezzo / prezzo_minimo` per quel prodotto — ogni prodotto conta una volta, è un indice di prezzo e non di spesa — e viaggia con `index_products`: un negozio senza prodotti in comune ha `index: null` e sta in fondo. I filtri (finestra, ricerca su nome e sigla, categoria) restringono sia i totali dei negozi sia i confronti. `GET /api/receipt-stores?months=&q=&category=&limit=&offset=`; le righe senza prodotto restano nei totali del negozio e sono dichiarate a parte, fuori dal confronto.
- **Nothing else writes receipts.** The import is the only writer: there is no endpoint to correct a line, re-point a receipt at another movement or delete one, and `receipt_item` / `receipt_discount` cascade from `receipt` for whoever writes that endpoint later. A wrong link or a misread line today is not fixable through the API, and the screen that would make it fixable is the next slice of section 5.19 — so a receipt is written once, correctly, or not at all.
