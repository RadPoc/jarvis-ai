# Guide d'Intégration Siri Shortcuts & iOS — JARVIS V0.6

Ce guide détaille la configuration pas-à-pas d'un Raccourci Apple iOS permettant d'interagir avec votre assistant **JARVIS** vocalement via **Siri**, depuis n'importe où grâce au réseau chiffré **Tailscale**.

---

## 1. Prérequis

1. **iPhone connecté à Tailscale** :
   - L'application Tailscale doit être installée sur l'iPhone et connectée au même tailnet.
   - IP Tailscale du PC Windows JARVIS : `<YOUR_PC_TAILSCALE_IP>` (ex. `100.64.0.10`)
   - IP Tailscale de l'iPhone : `<YOUR_IPHONE_TAILSCALE_IP>` (ex. `100.64.0.20`)
2. **Serveur JARVIS allumé** :
   - Écoute sur le port sécurisé HTTPS `8443` (ou HTTP `8000`).
3. **Clé API configurée (JARVIS_API_KEY)** :
   - Définie dans votre fichier `.env` sur le PC Windows.
   - Exemple : `JARVIS_API_KEY=votre_cle_secrete_12345`

---

## 2. Création du Raccourci "Demande à Jarvis" dans iOS

Ouvrez l'application **Raccourcis** sur votre iPhone et appuyez sur le bouton **`+`** (en haut à droite) pour créer un nouveau raccourci.

### Étape 1 : Nommer le raccourci
- Touchez le titre en haut et renommez-le en : **`Demande à Jarvis`** (ou simplement **`Jarvis`**).
- *Ce nom sera le déclencheur vocal Siri : « Dis Siri, demande à Jarvis ».*

### Étape 2 : Action "Dicter du texte" (ou "Demander une entrée")
- Touchez **Ajouter une action**.
- Recherchez **Dicter du texte** (Catégorie Médias / Parole).
- Réglez la langue sur : `Français (France)`.
- Option d'arrêt : `Après une pause`.

*(Alternative textuelle : vous pouvez utiliser l'action "Demander une entrée" avec le type "Texte").*

### Étape 3 : Action "Obtenir le contenu de l'URL"
- Recherchez **Obtenir le contenu de l'URL** (Catégorie Réseau).
- Renseignez les paramètres suivants :
  - **URL** : `https://<YOUR_PC_TAILSCALE_IP>:8443/voice`
  - Touchez **Afficher plus** :
    - **Méthode** : `POST`
    - **En-têtes** :
      - Touchez *Ajouter un nouveau champ* :
        - Clé : `Content-Type`
        - Texte : `application/json`
      - Touchez *Ajouter un nouveau champ* :
        - Clé : `Authorization`
        - Texte : `Bearer VOTRE_JARVIS_API_KEY` *(remplacez par votre vraie clé)*
    - **Corps de la requête** : `JSON`
      - Touchez *Ajouter un nouveau champ* :
        - Type : `Texte`
        - Clé : `transcript`
        - Valeur : Sélectionnez la variable **Texte dicté** de l'Étape 2.

### Étape 4 : Action "Obtenir la valeur d'un dictionnaire"
- Recherchez **Obtenir la valeur d'un dictionnaire**.
- Paramètres :
  - Clé : `message`
  - Dans : **Contenu de l'URL** (le JSON renvoyé par JARVIS).

### Étape 5 : Action "Énoncer le texte" (Réponse Vocale Siri)
- Recherchez **Énoncer le texte**.
- Paramètres :
  - Texte : Sélectionnez la variable **Valeur du dictionnaire**.
  - Langue : `Français (France)`.
  - Vitesse / Voix : selon votre préférence.

---

## 3. Alternative : Lecture directe de la voix Edge Neural HD

Si vous souhaitez que l'iPhone diffuse la voix neuronale HD française générée directement par le serveur (Edge-TTS) plutôt que la voix native de Siri :

1. Au lieu d'extraire la clé `message`, extrayez la clé `audio_base64`.
2. Ajoutez l'action **Décoder avec Base 64** :
   - Mode : `Décodage`.
3. Ajoutez l'action **Lire le son** (Catégorie Médias).

---

## 4. Test et Utilisation

1. **Test manuel** : Appuyez sur le bouton de lecture en bas à droite de l'éditeur de raccourci. Dites par exemple :
   *« Quelle est la météo à Paris ? »* ou *« Mets le volume à 30 »*.
2. **Vérification** : JARVIS exécute la directive ou répond vocalement.
3. **Usage mains libres** :
   - Activez Siri en disant : **« Dis Siri, demande à Jarvis »**.
   - Siri vous écoute, transmet votre ordre chiffré à Windows via Tailscale, et vous énonce la réponse instantanément !

---

## 5. Dépannage & Bonnes Pratiques

- **Erreur 401 Unauthorized** : Vérifiez que la valeur du header `Authorization` est bien `Bearer <votre_clé>` et correspond exactement à `JARVIS_API_KEY`.
- **Délai d'attente (Timeout)** : Assurez-vous que l'application Tailscale sur iPhone indique bien l'état « Connecté ».
- **Certificat auto-signé HTTPS** : Si Safari ou Raccourcis bloque la connexion SSL locale, vérifiez que le profil du certificat JARVIS est approuvé dans *Réglages > Général > Informations > Réglages des certificats*.
