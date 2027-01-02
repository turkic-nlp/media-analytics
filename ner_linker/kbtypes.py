"""Type of a Wikidata item from its short description ("Kazakh politician (born 1953)" -> PER). Standard library only.

TurkicLex holds names and descriptions but no classes (P31), so the head noun of the description decides. Lists were made from the
head nouns of all 5.2 million English descriptions; the 1,500 most frequent cover 98 % of them.
"""
import re

SKIP = None             # not something a news article names: Wikimedia pages, numbers, characters, species, stars, surnames


def _s(x):
    return frozenset(x.split())


HEAD = {
    "PER": _s("""politician player actor actress researcher footballer writer painter singer journalist artist historian rower musician poet
        director composer architect scientist statesperson physician officer lawyer engineer teacher photographer businessman wrestler economist
        diplomat sculptor businessperson novelist mathematician mangaka physicist academic general producer personnel scholar cyclist author
        screenwriter philosopher skater chemist rabbi botanist announcer victim jurist singer-songwriter swimmer designer priest bishop idol boxer
        professor judge soldier pianist translator activist racer manager dancer critic cricketer linguist archaeologist king athlete psychologist
        rapper driver minister illustrator competitor musher sociologist biologist son gymnast judoka seiyū seiyu skier noble astronomer official
        guitarist playwright editor theologian leader referee president educator conductor fencer tarento entrepreneur entomologist person coach
        songwriter sportsperson comedian presenter violinist geologist cinematographer mayor runner philologist bureaucrat surgeon governor banker
        geographer biathlete daughter animator filmmaker psychiatrist prince executive anthropologist cardinal zoologist weightlifter librarian
        drummer killer murderer sprinter archbishop admiral doctor pastor shooter engraver sailor jockey golfer jumper explorer biochemist wife
        canoeist head commander duo personality servant dj essayist lyricist emperor empress princess musicologist unionist attorney developer
        merchant fighter daimyo theorist choreographer nobleman administrator revolutionary statesman aviator consort representative cartoonist monk
        pilot rakugoka chef organist magistrate missionary karateka samurai queen bassist saint collector duke archer farmer kickboxer rider pedagogue
        founder inventor agronomist boatracer paleontologist orientalist equestrian owner veterinarian printer aristocrat host pharmacist father
        printmaker candidate naturalist noblewoman senator dentist khan performer saxophonist industrialist esperantist geneticist statistician
        businesswoman sultan practitioner philanthropist archivist diver clergyman master thrower marshal mountaineer cleric agent ace internist
        patriarch mother astrophysicist ornithologist barrister cellist lady neuroscientist calligrapher folklorist youtuber physiologist secretary
        microbiologist criminal count curler worker soprano triathlete neurologist astronaut pediatrician curator chief bobsledder ambassador
        caricaturist ecologist pope woman man boy girl cosmonaut premier chancellor shah emir amir imam mufti ayatollah cleric sheikh spokesperson
        spokesman spokeswoman chairman chairwoman chairperson chairperson ceo deputy parliamentarian legislator mp congressman congresswoman
        statistician blogger influencer model_ vlogger streamer model-actress goalkeeper striker midfielder defender grandmaster chess-player
        sambist wrestler lifter boxer kurash fighter akyn akın ozan aşık poetess prosecutor detective investigator dissident warlord militant
        terrorist jihadist dictator politician-lawyer peasant slave pirate spy gangster robber oligarch billionaire investor broadcaster
        newsreader tenor baritone mezzo-soprano flautist trumpeter violist harpist organist percussionist instrumentalist multi-instrumentalist
        vocalist folk-singer dramatist humorist satirist columnist reporter correspondent publicist memoirist diarist biographer lexicographer
        turkologist turcologist ethnographer ethnologist demographer criminologist epidemiologist virologist oncologist cardiologist gynecologist
        immunologist pathologist anatomist radiologist nurse midwife urologist dermatologist ophthalmologist orthodontist psychotherapist
        psychoanalyst climatologist meteorologist oceanographer seismologist hydrologist mineralogist crystallographer metallurgist cartographer
        surveyor builder carpenter goldsmith jeweler jeweller potter ceramist weaver tailor blacksmith gardener brewer butcher baker cook hunter
        fisherman miner planter rancher aristocrats sportswoman sportsman basketballer volleyballer handballer canoer kayaker surfer snowboarder
        snooker_player cueist ski-jumper luger bowler hurdler pentathlete decathlete heptathlete marathoner race-walker walker motorcyclist
        motorcycle-racer umpire official scout sportscaster commentator anchor moderator impresario agent gallerist restorer conservator
        heir heiress countess duchess baroness baron marquis viscount margrave landgrave elector prince-elector regent knight squire
        nun abbot abbess hermit prophet apostle martyr mystic sufi preacher evangelist deacon vicar chaplain nuncio metropolitan
        brother sister husband child infant socialite courtesan concubine consul legate senator tribune praetor quaestor satrap pharaoh
        paralympian olympian medalist esports-player gamer programmer hacker technologist futurist strategist consultant accountant
        auditor broker trader financier stockbroker publisher_person bookseller bookbinder typographer typesetter lithographer etcher draftsman draughtsman
        potter glassmaker luthier watchmaker clockmaker instrument-maker bibliographer bibliophile numismatist philatelist genealogist
        egyptologist sinologist iranologist assyriologist indologist hellenist latinist classicist medievalist byzantinist semiticist slavist
        germanist romanist anglicist esperantologist logician astrologer alchemist magician illusionist clown acrobat stuntman puppeteer mime
        ballerina ballet-dancer figure-skater costumer stylist hairdresser barber supermodel centenarian supercentenarian survivor refugee
        bodybuilder powerlifter strongman wrestler sumo rikishi ringyoshi go-player shogi-player""") - _s("model_ kurash snooker_player publisher_person"),
    "LOC": _s("""village settlement island commune townland municipality town river street mahalle building city mountain parish place church district
        lake township comune neighborhood neighbourhood station mosque islet chapel hotel castle locality dam hill house area county park watercourse
        cemetery hamlet capital fountain bridge ward reef airport crater region shoal avenue gmina square province strip rock alley temple suburb
        frazione stadium tower peninsula villa borough block thoroughfare agrotown bay mansion monastery road range subdivision spring tomb quarter
        hammam mound tumulus cistern caravanserai arrondissement canal valley stream fortress mine highway cathedral mausoleum palace canton gate
        country reserve shrine cave cape skyscraper arcade barony fort subdistrict raion governorate comarca reservoir glacier lighthouse zone
        powiat republic tributary cul-de-sac boulevard lowland garden château chateau waterfall lodge state sea ocean strait gulf desert plateau
        plain steppe oasis coast beach forest wood woodland mountains hills ridge peak summit volcano pass canyon gorge ravine delta lagoon marsh
        swamp wetland pond brook creek harbour harbor port dock pier marina lock tunnel viaduct aqueduct interchange crossroads intersection
        crossing junction border territory dependency colony protectorate prefecture oblast krai okrug voivodeship voivodship department_ emirate sultanate
        kingdom empire khanate principality duchy continent subcontinent archipelago atoll cay continent hemisphere subregion microregion macroregion
        mesoregion metropolis megacity megalopolis metropolitan conurbation agglomeration settlement_ selo aul ovul auyl kishlak qishloq köy
        rayon il ilçe nahiye bucak vilayet sanjak eyalet uezd volost guberniya selsoviet sovkhoz kolkhoz khutor stanitsa posyolok
        municipality-with-town-privileges mahallah farm farmhouse manor estate homestead ranch hut cottage bungalow barn mill windmill watermill
        lighthouse observatory_ pyramid ziggurat necropolis catacomb crypt dolmen menhir petroglyph hillfort citadel acropolis bastion wall
        madrasa_ minaret synagogue pagoda stupa gurdwara mandir basilica abbey priory convent hermitage baptistery tekke lodge türbe turbe
        shopping mall_ marketplace bazaar market plaza piazza promenade embankment quay footpath trail path route motorway freeway expressway
        railway_line metro_station stop halt depot seaport heliport airfield airbase spaceport cosmodrome base barracks camp internment
        prison jail penitentiary arena velodrome racecourse racetrack circuit venue hippodrome gymnasium pool playground zoo aquarium
        arboretum greenhouse skatepark campus dormitory quarry pit well geyser fjord inlet cove sound channel_ headland isthmus spit sandbar
        bank_ basin watershed drainage catchment moor heath meadow pasture field_ polder dune salt_flat depression crater_ exclave enclave
        municipality-level neighbourhoods barangay barrio upazila tehsil taluk mandal panchayat banner league_ sum aimag dzong ksour ksar
        neighborhood_ ville subprefecture suburb_ localities chef-lieu civil_parish freguesia concelho comuna judet županija opština obshtina
        powiat sołectwo osada osiedle kreis landkreis bezirk gemeinde ortsteil stadtteil verwaltungsgemeinschaft amt landscape geopark
        subdivision_ townsite ghost_town shipwreck apartment apartments pavilion gatehouse bungalow embassy consulate warehouse facade
        lyceum_ gallery_ caldera massif cliff grotto sinkhole iceberg icefield moraine nunatak seamount trench trough rise plate"""),
    "ORG": _s("""club university company school museum organization organisation party newspaper band team label library publisher agency department
        institution periodical magazine journal channel theatre theater cinema bank airline league hospital studio institute college ministry
        committee association center centre business manufacturer brand chain website government society group federation confederation union
        parliament senate assembly council court commission authority administration directorate bureau office service army navy force brigade
        regiment battalion squadron corps militia police fund foundation charity ngo corporation conglomerate holding enterprise startup firm
        operator carrier broadcaster_ network portal outlet station_ newsagency newswire orchestra choir ensemble troupe quartet trio boyband
        girlgroup supergroup academy kindergarten lyceum gymnasium_ conservatory seminary madrasa faculty laboratory think_tank observatory
        archive archives clinic polyclinic pharmacy restaurant café cafe brewery winery distillery factory plant_ refinery shipyard automaker body
        carmaker retailer supermarket bookstore consultancy insurer exchange cooperative guild order brotherhood sect denomination diocese
        archdiocese eparchy church_ alliance coalition bloc movement front faction legislature cabinet embassy_ consulate_ organisation
        intergovernmental supranational secretariat tribunal ombudsman regulator branch division unit delegation mission selection squad_
        side franchise gang cartel mafia syndicate cult lodge_ subsidiary producer_ distributor developer_ contractor utility weekly daily
        tabloid broadsheet publication_ radio television_ blog platform_ marketplace_ gang_ militant_group"""),
    "EVENT": _s("""season competition tournament event battle championship championships election elections war match race edition events competitions
        conflict siege attack festival earthquake hurricane typhoon cyclone storm flood tornado wildfire tsunami eruption pandemic epidemic outbreak
        revolution uprising rebellion revolt coup massacre genocide murder assassination shooting bombing explosion accident crash disaster
        incident riot riots protest protests demonstration demonstrations strike referendum summit_ conference congress forum exhibition expo
        fair olympics games cup prix grand_prix marathon derby playoffs playoff final finals qualification qualifiers ceremony holiday
        anniversary celebration convention operation campaign_ invasion offensive raid airstrike hijacking kidnapping trial scandal crisis
        famine plebiscite vote impeachment inauguration coronation funeral pageant contest cup_ tour rally regatta open masters biathlon
        triathlon meet meeting census treaty_ participation nations deportation purge exodus famine derailment collision landslide avalanche
        blackout heatwave drought tournament_ seasons editions stage_ round leg_"""),
    "MISC": _s("""album film song episode series novel single track model manuscript game book painting ep title mission story award play sculpture
        statue software program show opera medal video law treaty newspaper_ vehicle aircraft car smartphone poster anthem musical act mixtape
        currency device constitution code agreement resolution declaration protocol convention_ movie documentary cartoon anime manga sitcom
        soap drama telenovela webtoon comic comics novella ballad symphony concerto sonata ballet hymn march soundtrack compilation remix
        magazine_ dictionary encyclopedia encyclopaedia textbook memoir autobiography biography epic saga prize medal order_ decoration
        scholarship app application browser compiler engine console processor chip tablet laptop computer satellite spacecraft rocket missile
        launcher ship frigate destroyer submarine cruiser ferry yacht tank rifle pistol gun helicopter fighter_ bomber drone airliner train
        locomotive tram bus truck motorcycle suv sedan bill decree directive programme project initiative plan strategy vaccine drug
        medication cryptocurrency stock beer wine cigarette dish drink monument stolperstein memorial religion language dialect script alphabet"""),
}
HEAD = {k: frozenset(w for w in v if not w.endswith("_")) for k, v in HEAD.items()}
NOT_NAMED = _s("""category template date species character number point genus page asteroid galaxy star gene syllable month overview article compound year
    family taxon module verse name isotope mineral list ideograph letter term form relations class process subfamily subspecies tribe planet
    exoplanet nebula cluster disease day phenotype cognomen nomen baronetcy subgenus type decade element protein enzyme supernova constellation
    quasar pulsar meteorite tribe_ order_ phylum kingdom_ century millennium wednesday thursday friday saturday sunday monday tuesday wikimedia
    demographics discography breed cultivar variety genre subgenre poem system epigram surname concept theorem""")
_LOOKUP = {w: t for t in ("MISC", "EVENT", "ORG", "LOC", "PER") for w in HEAD[t]}
_LOOKUP.update((w, SKIP) for w in NOT_NAMED)

_PAREN = re.compile(r"\([^)]*\)?")
_CUT = re.compile(r"\s*(?:[,;:/]| (?:in|of|from|by|for|who|that|which|located|based|at|on|with|between|near|to|and|used|published|written|directed|within|"
                  r"under|about|since|during|formed|created|founded|held|where|whose|serving|working|born|as|is|was|or|&|made|built|played|found|"
                  r"performed|composed|developed|designed|produced|associated|operating|headquartered|flowing|situated|known|belonging|organi[sz]ing|governing|operated|owned|dedicated|responsible)(?= )).*")
_SKIP = re.compile(r"wikimedia|unicode|wikipedia|wikidata|taxonomy|family name|given name|surname|gregorian|hebrew calendar|natural number|prime number|"
                   r"hangul|disambiguation|species of|genus of|protein-coding|scientific article|scholarly|holocaust victim|"
                   r"vocal track|cjk|holonym|patronymic|bible|quran|isotope")
_LIFE = re.compile(r"\((?:c\. |ca\. |b\. |d\. )?(?:born|died|fl\.|active|\d{3,4}) ?[^()]*\)|\bborn\b")
_ENDS_PER = re.compile(r"(?:ist|ian|woman|(?<!hu)man|logist|grapher|nik|or|er)$")
_NATION = re.compile(r"^(?:former |late |retired |professional |soviet |american )*[\w-]+(?:ish|ese|ian|ean|bek|kh|yz|men|tar|ani|aqi|eli|ch|ss|ek|an|i) ")
_PHRASE = (("ORG", re.compile(r"\b(?:lower|upper) house of\b")),
           ("LOC", re.compile(r"\b(?:mountain range|island chain|prefecture-level|region administered|fortified complex|extension of the \w+ ocean|landmass|natural satellite)\b")),
           ("PER", re.compile(r"\b(?:secretary-general of|speaker of|head of (?:state|government)|member of (?:the )?[\w ]*(?:parliament|house|congress|assembly|duma|council)|prime minister|"
                              r"first lady|(?:president|king|queen|emperor|ruler|leader|mayor|governor|minister|chairman|head) of)\b")),
           ("LOC", re.compile(r"\b(?:capital (?:and|of|city)|federal subject|sovereign state|administrative (?:center|centre|division|unit)|autonomous (?:region|republic|okrug)|"
                              r"transcontinental country|country in|city in|region (?:in|of)|unincorporated community|census-designated)\b")),
           ("ORG", re.compile(r"\b(?:football club|sports club|sports team|national (?:\w+ ){0,3}team|television (?:channel|station|network)|radio station|news agency|"
                              r"political party|law enforcement|military (?:unit|alliance|branch)|terrorist (?:group|organi[sz]ation)|trade bloc|(?:record|publishing) (?:label|house)|"
                              r"international organi[sz]ation|armed forces|central bank|legislature|(?:musical|music|pop|rock|girl|boy|militant) group)\b")),
           ("MISC", re.compile(r"\b(?:television (?:series|program|programme|show)|tv series|video game|short story|social (?:media|network))\b")))


_ETHNIC = re.compile(r"\bethnic(?:ity| group| minority)|\b(?:indigenous|turkic|nomadic) people|ethno")
_ANY = (("PER", re.compile(r"\b(?:journalist|author|poet|writer|politician|linguist|historian|scientist|actor|singer|ethnograph(?:er)?)\b.*(?:\(|\bborn\b|,)")),
        ("ORG", re.compile(r"\b(?:organi[sz]ation|company|club|party|agency|institution|ministry|alliance|union|university|newspaper|corporation|association)\b")),
        ("LOC", re.compile(r"\b(?:district|province|republic|region|city|town|village|island|settlement|country|territory|cathedral|church|line in|uezd|уезд)\b")),
        ("EVENT", re.compile(r"\b(?:war|crash|competition|tournament|championships?|attacks?|elections?)\b")))


def head(d):
    """Head noun of an English description: 'village in Belarus' -> 'village'."""
    d = _PAREN.sub(" ", d.lower()).strip()
    w = _CUT.sub("", d).strip(" .-").split()
    return w[-1] if w else ""


def type_en(d):
    """PER, LOC, ORG, EVENT, MISC, OTHER, or None for items that are left out."""
    low = d.lower()
    if _SKIP.search(low):
        return SKIP
    if _ETHNIC.search(low):
        return "OTHER"
    h = head(low)
    if h == "community" or h.endswith("community"):
        return "LOC"
    for t, r in _PHRASE:
        if r.search(low) and _LOOKUP.get(h, "") not in ("EVENT", "MISC", "PER") and h not in ("list", "history", "flag"):
            return t
    if h in _LOOKUP:
        t = _LOOKUP[h]
        return "PER" if t is SKIP and _LIFE.search(low) and _NATION.match(low) else t
    if h.endswith("s") and h[:-1] in _LOOKUP and _LOOKUP[h[:-1]] in ("ORG", "EVENT", "MISC", "LOC"):
        return _LOOKUP[h[:-1]]
    if _LIFE.search(low) and (not h or _ENDS_PER.search(h) or _NATION.match(low)):
        return "PER"
    if re.fullmatch(r"\W*\(?(?:c\. ?)?\d{3,4}\s?[-–—]\s?(?:\d{3,4})?\)?\W*", low):
        return "PER"
    if _ENDS_PER.search(h) and _NATION.match(low) and len(h) > 4:
        return "PER"
    for t, r in _ANY:
        if r.search(low):
            return t
    return "OTHER"


# Items without an English description: the most frequent words of the Russian and Turkish ones
_OTHER = (
    (SKIP, re.compile(r"викимеди|шаблон|категория|страница значений|фамилия|имя$|vikimedya|kategori|şablon|soyad|\bvid\b|вид (?:раст|насек|жив)|род (?:раст|насек)|cins|türü|liste|астероид|asteroit|галактик")),
    ("PER", re.compile(r"\(\W*(?:d|doğ)\. \d|\bпредседатель\b|политик|футболист|актёр|актер|актриса|писател|учён|ученый|поэт|художник|журналист|певец|певица|историк|деятель|спортсмен|композитор|режисс|"
                       r"полковник|генерал|герой|врач|инженер|игрок|тренер|борец|боксёр|siyasetçi|futbolcu|oyuncu|yazar|şair|gazeteci|ressam|bilim insanı|akademisyen|şarkıcı|"
                       r"tarihçi|müzisyen|besteci|yönetmen|sporcu|mimar|asker|araştırmacı|politikacı|basketbolcu|voleybolcu")),
    ("LOC", re.compile(r"деревня|село|посёлок|поселок|город|река|озеро|улица|район|населённый пункт|хутор|станци|остров|гора|аул|мечеть|церковь|коммуна|муниципал|"
                       r"\bköy|mahalle|ilçe|şehir|kasaba|nehir|göl|\bada\b|\bdağ|belde|yerleşim|cami|kilise|il\b|belediye|semt|köprü|tepe")),
    ("ORG", re.compile(r"агентство|компания|клуб|университет|организация|партия|газета|журнал|институт|школа|музей|театр|группа|предприятие|завод|"
                       r"kulüb|kulüp|şirket|üniversite|parti|gazete|dergi|kurum|dernek|okul|müze|tiyatro|banka|takım|kuruluş|bakanlığ")),
    ("EVENT", re.compile(r"чемпионат|турнир|выборы|сражение|битва|война|сезон|матч|фестиваль|землетряс|savaş|şampiyona|turnuva|seçim|muharebe|sezon|festival|deprem|maç")),
    ("MISC", re.compile(r"фильм|альбом|песня|роман|книга|сериал|картина|игра|премия|орден|медаль|film|albüm|şarkı|roman|kitap|dizi|oyun|ödül|tablo")))


def type_other(d):
    low = d.lower()
    for t, r in _OTHER:
        if r.search(low):
            return t
    return "OTHER"
