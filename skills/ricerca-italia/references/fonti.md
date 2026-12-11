# Registro delle letture

Il controllo `citazioni.py` accetta un file JSON con una lista o un oggetto con chiave `letture`. Ogni voce può contenere `chiave`, `fonte`, `url`, `letto_il`, `metodo` e `stato`. Per `TESTO INTEGRALE` servono anche `testo`, percorso del file relativo al registro, e `sha256` del file. I testi e il registro sono forniti o creati dall'utente fuori dal plugin. `--help` documenta gli stati e i codici di uscita. Il controllo è euristico e non verifica la vigenza, la provenienza o l'effettiva lettura della fonte.
