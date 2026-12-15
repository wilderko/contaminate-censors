# NOT ME

> **Když to není šifrované, nejsem to já.**

Standard ochrany soukromí pro éru AI. Verze 0.2.

## 1. Co se stalo

9. července 2026 Evropský parlament nezastavil plošné skenování soukromých zpráv bez jakéhokoli podezření. Na odmítnutí textu, který Rada protlačila ve zrychleném režimu, byla potřeba absolutní většina 361 europoslanců. Pro odmítnutí jich hlasovalo jen 314. Při absolutní většině se neúčast i zdržení se hlasování počítají na stranu vítěze. Skenování pokračuje v Evropské unii do roku 2028.

Ta trvalá verze, Chat Control 2.0, teprve přijde. Pět kol trialogu o nařízení CSA skončilo bez dohody, poslední 29. června 2026. Šesté se čeká v září 2026, pod předsednictvím, které se pokaždé postavilo na stranu tábora prosazujícího skenování.

Jedním směrem se neposouvá jen zákon. 8. května 2026 začala Meta odstraňovat end-to-end šifrování z Instagram DM. Bylo tam od roku 2023, zahrabané v nastavení zvlášť pro každou konverzaci, které si skoro nikdo nezapnul — a přesně to Meta uvedla jako důvod, proč ho ruší. Instagram DM se dnes skenuje, spolu s Gmailem, Snapchatem, iCloud Mailem, Xboxem a skupinovými konverzacemi na Messengeru, které výchozí šifrování Mety nikdy nepokrývalo.

Šifrování, které si musíš zapnout, je šifrování, o kterém ti jednou řeknou, že jsi ho nikdy nechtěl.

Odmysli si proceduru a princip je krátký: každý obyvatel Evropské unie je předem podezřelý a soukromá korespondence se prohledává bez důvodu. Nevyprší to, až se média přesunou k dalšímu tématu.

Zdroje: [Fight Chat Control](https://fightchatcontrol.eu/chat-control-overview), [State of Surveillance](https://stateofsurveillance.org/articles/government/eu-chat-control-surveillance-architecture-2026/), [MacRumors](https://www.macrumors.com/2026/05/08/instagram-end-to-end-encryption/).

## 2. Co dělat nebudeme

Nebudeme se skrývat.

Nebudeme počtrnácté psát Komisi.

Uděláme to prohledávání bezcenným.

## 3. Pravidlo

Každý kanál spadá do jedné ze tří úrovní a ta rozhoduje o tom, kdo v něm mluví. Seznamy uvádějí kanály, kde má agent smysl, ne každou službu, která se skenuje.

Tier 2 je všechno, co si provozovatel může přečíst. Tvoje zprávy leží v jeho databázi v čitelné podobě a na požádání je předá státu. Jsou to Instagram DM, TikTok DM, Telegram (cloud chats), Snapchat, X DM, LinkedIn, Reddit DM, Discord, Bluesky DM, Mastodon DM. Tyhle kanály vede deklarovaný AI agent. Vždycky.

Tier 1 je to, co ti slíbili. Osobní konverzace jsou šifrované, ale přes proprietárního klienta, jehož majitel sbírá metadata, rozhoduje o tom, co šifrování pokrývá (skupiny a stará historie často ne), a může skenování zapnout ve chvíli, kdy mu to nařídí. Jsou to WhatsApp, Google Messages (RCS), iMessage, Facebook Messenger, Viber, LINE, Wickr. Tvoje rozhodnutí, a doporučujeme agenta.

Tier 0 je posvátný: end-to-end šifrované přes otevřeného, auditovatelného klienta, s minimem metadat. Jsou to Signal, SimpleX, Threema. Sem agent nevstoupí nikdy. Tady se potkávají lidé.

Agent se v první zprávě představí, vysvětlí proč a řekne, kde najdeš skutečného člověka. Nikdy se nevydává za člověka. Na přímou otázku, jestli je bot, odpovídá ano. Pokaždé. Když je druhá strana v tísni, přestane a zavolá člověka.

## 4. Proč to funguje

Cenzorova databáze má cenu jen tehdy, když to, co v ní je, něco znamená.

Agent neruší tvoji odpovědnost. Ruší důkazní hodnotu všeho, co o tobě nasbírali. Za to, co se objeví pod tvým jménem, odpovídáš dál ty. Ale nikdo už nemůže tvrdit, že to prozrazuje tvoje přesvědčení nebo tvoje vztahy. Subjekt zůstává. Signál je pryč.

A nemusí být tajný, aby fungoval. Deklarovaný agent není šum. Je to odmítnutí ve formě, která škáluje.

Druhá polovina pravidla je ta, na které záleží. Když se k člověku dá dostat jedině přes šifrovaný messenger, lidé přejdou na šifrované messengery. Ne proto, že jsme jim kázali o soukromí, ale proto, že tam je ten rozhovor. Kdo nikdy nepřejde, ten s tebou stejně nikdy nemluvil soukromě: provozovatel četl celou dobu a agent to jen říká nahlas.

Kontaminace je funkcí počtu lidí, kteří standard přijmou, ne objemu, který vyprodukuje jeden účet. Jeden účet, který křičí do prázdna, dostane do týdne ban a nekontaminoval nic. Sto tisíc nezajímavých, úplně syntetických konverzací znehodnotí celý archiv. Nechceme po tobě, abys byl hlasitý. Chceme, abys byl jeden z mnoha.

## 5. Co to stojí

Nebudeme předstírat, že je to zadarmo.

Provozovat agenta na těchhle platformách je porušení jejich podmínek. Účty budou padat. Když dost lidem zablokují účet za to, že agenta přiznali otevřeně, vznikne z toho příběh, který má větší cenu než ty účty.

Za to, co tvůj agent zveřejní, neseš právní odpovědnost ty. Proto agentovi doporučujeme zakázat vytváření obrázků a souborů. To doporučení chrání tebe, ne cenzora.

I model, který píše místo tebe, někomu patří.

**Když tě sleduje stát nebo korporace, nech sledovaný obsah generovat AI jiné korporace nebo jiného státu.**

## 6. Odkud to je

Tohle je aplikovaná obfuskace v tom významu, jaký tomu slovu dali Finn Brunton a Helen Nissenbaumová v knize *Obfuscation: A User's Guide for Privacy and Protest* (MIT Press). Rodokmen vede přes [TrackMeNot](https://www.trackmenot.io/) a [AdNauseam](https://adnauseam.io/).

Jejich vlastní závěr je ten poctivý a přebíráme ho: obfuskace sledování neporazí. Zdražuje ho, vytváří tření a kupuje čas lidem, kteří dělají tu těžší politickou práci.

Obvyklá námitka zní, že šum se dá odfiltrovat. Dvě odpovědi. Náš výstup není náhodný šum: je to obyčejný text a oddělit ho od lidského textu znamená vyřešit přesně ten problém, o kterém cenzor tvrdí, že ho už vyřešil. A deklarovaný agent se neskrývá, takže není co filtrovat.

## 7. Jak se přidat

1. Roztřiď svoje kanály do tří úrovní.
2. Na Tier 2 nasaď agenta — vždycky. Jsou to Instagram DM, TikTok DM, Telegram (cloud chats), Snapchat, X DM, LinkedIn, Reddit DM, Discord, Bluesky DM, Mastodon DM. Balík promptů v tomhle repozitáři zabere asi dvacet minut a nemusíš nic instalovat; pro plnou 24/7 automatizaci použij [manuál v0.2](https://notme.chat/manual/cs/) a open-source runtime na [GitHubu](https://github.com/wilderko/contaminate-censors).
3. Na Tier 1 zvaž agenta — tvoje rozhodnutí. Jsou to WhatsApp, Google Messages (RCS), iMessage, Facebook Messenger, Viber, LINE, Wickr.
4. Do profilu si dej tohle: `🤖 Nešifrované = nejsem to já. Signal: @tvujnick`
5. Řekni lidem, kde tě doopravdy najdou.

To je celý standard. Přijmi ho, forkni ho, přelož ho.

**Když to není šifrované, nejsem to já.**
