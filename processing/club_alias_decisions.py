"""Alias decisions: Wikidata club label -> canonical club name in the match data.
Decisions below were made by Claude (football knowledge) from data/processed/club_alias_review.csv; every entry is a men's first-team football
club with the same identity. Stored with decided_by='claude-proposed' so they can be audited / overridden by editing this file.
Excluded on purpose: basketball/volleyball/handball/women's/youth/reserve teams that share a club name (e.g. 'Real Madrid Baloncesto', 'Valencia BC')."""
DECISIONS = {
 "Galatasaray S.K.": "Galatasaray", "U.C. Sampdoria": "Sampdoria", "FC Bayern Munich": "Bayern Munchen", "Real Madrid Club de Fútbol": "Real Madrid",
 "Olympique de Marseille": "Olympique Marseille", "S.L. Benfica": "Benfica", "Inter Milan": "Inter", "RCD Espanyol de Barcelona": "Espanyol Barcelona",
 "Bologna F.C. 1909": "Bologna FC", "Atalanta BC": "Atalanta", "Fenerbahçe Istanbul": "Fenerbahce", "Fenerbahçe S.K.": "Fenerbahce",
 "Parma Calcio 1913": "Parma FC", "SS Lazio": "Lazio Roma", "Olympique Lyonnais": "Olympique Lyon", "Sporting de Gijón": "Sporting Gijon",
 "Bayer 04 Leverkusen": "Bayer Leverkusen", "R.S.C. Anderlecht": "Anderlecht", "Stade Rennais F.C.": "Stade Rennes", "Standard Liège": "Standard",
 "Olympiacos F.C.": "Olympiakos", "Venezia F.C.": "AC Venezia", "Deportivo de A Coruña": "Deportivo La Coruna", "Beşiktaş J.K.": "Besiktas",
 "S.C. Braga": "Sp Braga", "FC Girondins de Bordeaux": "Girondins Bordeaux", "US Sassuolo Calcio": "Sassuolo Calcio", "Palermo F.C.": "US Palermo",
 "Unión Deportiva Almería": "UD Almeria", "Feyenoord Rotterdam": "Feyenoord", "Club Brugge K.V.": "Club Brugge", "Stade de Reims": "Stade Reims",
 "Real Betis Balompié": "Real Betis", "A.C. Perugia Calcio": "AC Perugia", "RB Leipzig": "RasenBallsport Leipzig", "RC Strasbourg Alsace": "RC Strasbourg",
 "Athletic Club": "Athletic Bilbao", "Borussia Mönchengladbach": "Bor. Monchengladbach", "KAA Gent": "Gent", "PAS Giannina F.C.": "Giannina",
 "Ascoli Calcio 1898 FC": "Ascoli Calcio", "Montpellier Hérault Sport Club": "Montpellier HSC", "U.S. Salernitana 1919": "Salernitana Calcio 1919",
 "Catania FC": "Calcio Catania", "Royal Antwerp F.C.": "Antwerp", "Cercle Brugge K.S.V.": "Cercle Brugge", "K.R.C. Genk": "Genk", "SBV Vitesse": "Vitesse",
 "Deportivo Alavés": "CD Alaves", "Racing de Santander": "Racing Santander", "Cádiz Club de Fútbol": "Cadiz CF", "Cheltenham Town F.C.": "Cheltenham",
 "Albacete Balompié": "Albacete", "Asteras Tripoli F.C.": "Asteras Tripolis", "Çaykur Rizespor": "Rizespor", "MKE Ankaragücü": "Ankaragucu",
 "Kasımpaşa S.K.": "Kasimpasa", "Como 1907": "Como Calcio", "TSG 1899 Hoffenheim": "1899 Hoffenheim", "Royal Excel Mouscron": "Mouscron",
 "G.D. Estoril Praia": "Estoril", "AEK Athens F.C.": "AEK", "Club Atlético Osasuna": "CA Osasuna", "Siena FC": "AC Siena", "Sint-Truidense V.V.": "St Truiden",
 "KV Mechelen": "Mechelen", "OFI Crete F.C.": "OFI", "SV Waldhof Mannheim": "Waldhof Mannheim", "SV Werder Bremen": "Werder Bremen", "K.V. Kortrijk": "Kortrijk",
 "N.E.C.": "NEC Nijmegen", "RC Celta de Vigo": "Celta Vigo", "Excelsior Rotterdam": "SBV Excelsior", "Stade Malherbe Caen": "SM Caen", "C.D. Santa Clara": "Santa Clara",
 "Sportkring Beveren": "Beveren", "A.C.R. Messina": "FC Messina", "Stade Brestois 29": "Stade Brest", "F.C. Paços de Ferreira": "Pacos Ferreira", "K.A.S. Eupen": "Eupen",
 "Gençlerbirliği S.K.": "Genclerbirligi", "Stevenage F.C.": "Stevenage Borough", "AC ChievoVerona": "Chievo Verona", "Sociedad Deportiva Huesca": "SD Huesca",
 "C.S. Marítimo": "Maritimo", "CD Tondela": "Tondela", "Fatih Karagümrük S.K.": "Karagumruk SK", "Royal Charleroi S.C.": "Charleroi", "AS Reggina 1914": "Reggina Calcio",
 "İstanbulspor A.Ş.": "Istanbulspor", "Sociedad Deportiva Compostela": "SD Compostela", "En Avant de Guingamp": "EA Guingamp", "Royale Union Saint-Gilloise": "Royal Union Saint-Gilloise",
 "KV Oostende": "Oostende", "Göztepe S.K.": "Goztep", "P.A.S. Lamia 1964": "Lamia", "A.S. Nancy-Lorraine": "AS Nancy", "C.D. Nacional": "Nacional", "S.V. Zulte Waregem": "Waregem",
 "Aris Thessaloniki F.C.": "Aris", "A.C. Ancona": "Ancona Calcio", "SSC Bari": "AS Bari", "ES Troyes AC": "ESTAC Troyes", "A.C. Reggiana 1919": "AC Reggiana",
 "Athens Kallithea F.C.": "Kallithea", "Burgos CF": "Real Burgos", "SC Preußen Münster": "Preussen Munster", "Benevento Calcio": "Benevento", "U.D. Leiria": "Leiria",
 "Clube Desportivo das Aves": "Aves", "Adana Demirspor": "Ad. Demirspor", "FC Sochaux-Montbéliard": "FC Sochaux", "US Livorno 1915": "AS Livorno",
 "K.S.C. Lokeren Oost-Vlaanderen": "Lokeren", "Le Mans F.C.": "Le Mans UC 72", "Lierse S.K.": "Lierse", "SV Wacker Burghausen": "Wacker Burghausen",
 "Kardemir Karabükspor": "Karabukspor", "C.F. Os Belenenses": "Belenenses", "Macclesfield Town F.C.": "Macclesfield", "RFC Seraing": "Seraing",
 "Recreativo de Huelva": "Recreativo Huelva", "Salamanca CF UDS": "UD Salamanca", "K Beerschot VA": "Beerschot VA", "K. Beerschot V.A.C.": "Beerschot VA",
 "Greenock Morton F.C.": "Morton", "Stirling Albion F.C.": "Stirling", "Raith Rovers F.C.": "Raith Rvs", "Hamilton Academical F.C.": "Hamilton",
 "Ionikos Nikaia F.C.": "Ionikos", "K.V.C. Westerlo": "Westerlo", "Associação Académica de Coimbra – O.A.F.": "Academica", "Gimnàstic de Tarragona": "Gimnastic",
 "Delfino Pescara 1936": "Pescara Calcio", "Omniworld Almere": "Almere City", "Panathinaikos B.C.": None,
}
DECISIONS = {k: v for k, v in DECISIONS.items() if v}
