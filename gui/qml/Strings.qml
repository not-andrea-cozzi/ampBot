pragma Singleton
import QtQuick

QtObject {
    readonly property string appName: "ScariMusicBot"

    // Navigazione
    readonly property string navAcquisition: "Acquisizione"
    readonly property string navDownload: "Download"
    readonly property string navRecorder: "Recorder"
    readonly property string navLibrary: "Libreria"
    readonly property string navCatalog: "Catalogo"
    readonly property string navVar: "var"
    readonly property string navScraper: "Scraper"
    readonly property string navSystem: "Sistema"
    readonly property string navActivity: "Attivita'"
    readonly property string navSettings: "Impostazioni"

    // Azioni comuni
    readonly property string addToQueue: "Aggiungi alla coda"
    readonly property string enqueue: "Accoda"
    readonly property string cancel: "Annulla"
    readonly property string save: "Salva"
    readonly property string reset: "Ripristina"
    readonly property string close: "Chiudi"
    readonly property string browse: "Sfoglia"
    readonly property string search: "Cerca"
    readonly property string clear: "Pulisci"
    readonly property string copy: "Copia"
    readonly property string exportLog: "Esporta"
    readonly property string retry: "Riprova"
    readonly property string reload: "Ricarica"
    readonly property string edit: "Modifica"
    readonly property string preview: "Anteprima modifiche"
    readonly property string useInVar: "Usa in var"
    readonly property string copyIsrc: "Copia ISRC"

    // Stati
    readonly property string emptyTitle: "Nessun elemento"
    readonly property string loading: "Caricamento..."
    readonly property string unsavedChanges: "Modifiche non salvate"
    readonly property string queueEmpty: "La coda e' vuota"
    readonly property string noSelection: "Seleziona un elemento per vederne i dettagli"

    // Gallery (solo sviluppo)
    readonly property string galleryTitle: "Design system"
    readonly property string gallerySubtitle: "Componenti, stati e token visivi"
    readonly property string light: "Chiaro"
    readonly property string dark: "Scuro"
    readonly property string system: "Sistema"
}
