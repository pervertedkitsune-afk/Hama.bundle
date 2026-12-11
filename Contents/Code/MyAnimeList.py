# -*- coding: utf-8 -*-
### MyAnimeList.net ###
# MyAnimeList API (beta ver.) (2):  https://api.myanimelist.net/v2/
# API json exemple:                 https://api.myanimelist.net/v2/anime/{id}
# MyAnimeList API Documentation:    https://myanimelist.net/apiconfig/references/api/v2

### Imports ###
import re
import os
import time
from common   import Log, Dict, SaveDict, DictString, UpdateDict, poster_rank, natural_sort_key, COMMON_HEADERS, GetMediaDir

### Constants ###
MYANIMELIST_MAX_QUERY_LEN = 64
MYANIMELIST_SEARCH_FIELDS = "id,title,alternative_titles,main_picture,start_date,media_type,num_episodes,nsfw"
MYANIMELIST_DETAIL_FIELDS = "id,title,alternative_titles,main_picture,pictures,start_date,synopsis,mean,genres,rating,studios,media_type,average_episode_duration,num_episodes,nsfw"
MYANIMELIST_URL_SEARCH    = "https://api.myanimelist.net/v2/anime?q={title}&limit=10&fields=" + MYANIMELIST_SEARCH_FIELDS
MYANIMELIST_URL_DETAILS   = "https://api.myanimelist.net/v2/anime/{id}?fields=" + MYANIMELIST_DETAIL_FIELDS
MYANIMELIST_CACHE_TIME    = CACHE_1HOUR * 24 * 7
RATING_VALUES             = { "g": "G - All Ages", "pg": "PG - Children", "pg_13": "PG-13 - Teens 13 and Older", "r": "R - 17+ (violence & profanity)", "r+": "R+ - Profanity & Mild Nudity", "rx": "Rx - Hentai" }

# Release/rip metadata tokens commonly found in anime folder names
RE_BRACKETS      = re.compile(r'\[[^\]]*\]|\{[^}]*\}')
RE_PARENS        = re.compile(r'\(([^()]*)\)')
RE_YEAR          = re.compile(r'^(?:19|20)\d{2}$')
RE_SEASON_PAREN  = re.compile(r'^(?:season|s)\s*0*(\d+)$|^0*(\d+)(?:st|nd|rd|th)\s+season$', re.IGNORECASE)
RE_SEASON_INLINE = re.compile(r'(?:^|\s)(?:season\s*0*(\d+)|s0*(\d+)(?:e\d+)?|0*(\d+)(?:st|nd|rd|th)\s+season)(?=\s|$)', re.IGNORECASE)
RE_TECH_START    = re.compile(
  r'(?:^|\s)(?:'
  r'(?:2160|1080|720|576|480)[pi]|4k|uhd|'
  r'web-?rip|web-?dl|bd-?rip|blu-?ray|dvd-?rip|hdtv|bdremux|remux|'
  r'10\s*bits?|8\s*bits?|hi10p?|'
  r'x26[45]|h\.?26[45]|hevc|av1|xvid|'
  r'flac|aac|opus|ddp|dd\+|dd2\.0|dd5\.1|ac3|dts|truehd|'
  r'dual[\s-]?audio|multi[\s-]?audio|uncensored|repack|proper|v\d+'
  r')(?=\s|$|-)',
  re.IGNORECASE
)
RE_TECH_PAREN    = re.compile(
  r'^(?:bd|dvd|web|hd|sd|1080p|720p|480p|2160p|hevc|x264|x265|10bit|8bit|dual[\s-]?audio|multi[\s-]?audio|v\d+|uncensored|sub|dub|raw)$',
  re.IGNORECASE
)
ROMAN_SEASONS    = {2: 'II', 3: 'III', 4: 'IV', 5: 'V', 6: 'VI'}

### Helper Functions ###
def to_unicode(val):
  if val is None:  return u""
  try:
    if isinstance(val, unicode):  return val
    if isinstance(val, str):      return val.decode('utf-8', 'ignore')
    return unicode(val)
  except NameError:
    return str(val)

def to_utf8(val):
  text = to_unicode(val)
  try:
    if isinstance(text, unicode):  return text.encode('utf-8')
  except NameError:
    pass
  return text

def url_quote(val):
  utf8_val = to_utf8(val)
  try:
    return String.Quote(utf8_val)
  except Exception:
    from urllib import quote
    return quote(utf8_val)

def get_pref(key, default=''):
  try:
    val = Prefs[key]
    return val if val not in (None, 'None') else default
  except Exception:
    return default

def has_client_id():
  cid = get_pref('MalApiClientID', '')
  return bool(cid and cid not in ('None', '', 'N/A'))

def get_headers():
  headers = {}
  headers = UpdateDict(headers, COMMON_HEADERS)
  headers = UpdateDict(headers, { 'X-MAL-CLIENT-ID': get_pref('MalApiClientID', '') })
  return headers

def append_nsfw(url):
  if get_pref('adult', False):
    return url + ('&' if '?' in url else '?') + 'nsfw=true'
  return url

def truncate_query(q, max_len=MYANIMELIST_MAX_QUERY_LEN):
  q = to_unicode(q).strip()
  if len(q) <= max_len:  return q
  cut = q[:max_len]
  if ' ' in cut:
    word_cut = cut.rsplit(' ', 1)[0].strip()
    if len(word_cut) >= max_len // 2:  return word_cut
  return cut.strip()

def FormatSearchTitle(raw_title):
  """ Clean a folder/series title for MAL API v2 search (max 64 chars).
      Returns (primary_query, alt_queries, season, year).
  """
  title = to_unicode(raw_title).strip()
  year, season, alt_titles = None, None, []

  # 1. Strip [bracket] and {brace} release tags (extract year if present inside)
  for m in RE_BRACKETS.finditer(title):
    inner = m.group(0)[1:-1].strip()
    if not year and RE_YEAR.match(inner):  year = inner
  title = RE_BRACKETS.sub(' ', title)

  # 2. Extract year, season, or alternate titles from (parentheses)
  for m in RE_PARENS.finditer(title):
    inner = m.group(1).strip()
    if not inner:  continue
    if RE_YEAR.match(inner):
      if not year:  year = inner
    else:
      sm = RE_SEASON_PAREN.match(inner)
      if sm:
        num = sm.group(1) or sm.group(2)
        if not season:  season = int(num)
      elif not RE_TECH_PAREN.match(inner):
        alt_titles.append(inner)
  title = RE_PARENS.sub(' ', title)

  # 3. Strip inline release/encoding specs (cut from first tech token onward)
  tm = RE_TECH_START.search(title)
  if tm:  title = title[:tm.start()]

  # 4. Extract & strip inline season marker (e.g. "S01", "Season 2", "2nd Season")
  sm = RE_SEASON_INLINE.search(title)
  if sm:
    num = sm.group(1) or sm.group(2) or sm.group(3)
    if not season:  season = int(num)
    title = title[:sm.start()] + ' ' + title[sm.end():]

  # 5. Normalize separators and whitespace
  if ' ' not in title and ('_' in title or '.' in title):
    title = re.sub(r'[._]+', ' ', title)
  title = re.sub(r'\s+', ' ', title).strip(' -_,:')

  primary = truncate_query(title)
  alts = []
  for alt in alt_titles:
    cleaned_alt = re.sub(r'\s+', ' ', alt).strip(' -_,:')
    if cleaned_alt:
      if season and season > 1:
        alts.append(truncate_query(u"{} Season {}".format(cleaned_alt, season)))
      alts.append(truncate_query(cleaned_alt))

  # If season > 1 and primary doesn't already mention it, add a season-qualified variant as fallback
  if season and season > 1 and primary:
    roman = ROMAN_SEASONS.get(season)
    if roman:  alts.insert(0, truncate_query(u"{} {}".format(primary, roman)))
    alts.append(truncate_query(u"{} Season {}".format(primary, season)))

  # Deduplicate while preserving order
  seen, unique_alts = set([primary.lower()] if primary else []), []
  for a in alts:
    if a and a.lower() not in seen:
      seen.add(a.lower())
      unique_alts.append(a)

  return primary, unique_alts, season, year

def GetPreferredTitle(node):
  """ Return the preferred title based on Prefs['MalTitleLanguage'] ('English' or 'Japanese').
      If multiple English names exist, pick the first one.
  """
  lang_pref     = get_pref('MalTitleLanguage', 'English')
  default_title = to_unicode(Dict(node, 'title'))
  alt_en        = Dict(node, 'alternative_titles', 'en')
  alt_ja        = to_unicode(Dict(node, 'alternative_titles', 'ja'))

  if lang_pref == 'English':
    if isinstance(alt_en, list):
      for item in alt_en:
        item_u = to_unicode(item).strip()
        if item_u:  return item_u
    else:
      en_u = to_unicode(alt_en).strip()
      if en_u:
        # If multiple English titles are packed with ';' or '|', pick the first one
        for sep in (u';', u'|'):
          if sep in en_u:
            first = en_u.split(sep, 1)[0].strip()
            if first:  return first
        return en_u
    return default_title

  if lang_pref == 'Japanese':
    return alt_ja if alt_ja else default_title

  return default_title

def normalize_compare(s):
  s = to_unicode(s).lower()
  s = re.sub(r'[\s\-_:;,\.!\?\'"/\\]+', ' ', s)
  return s.strip()

def matches_season(text, season):
  t = to_unicode(text).lower()
  if not season:  return False
  if season == 1:
    # Season 1 should NOT match explicit sequel markers
    return not re.search(r'(?:season\s*[2-9]|[2-9](?:nd|rd|th)\s+season|\b(?:ii|iii|iv|v)\b|\bpart\s*[2-9]|mini\b)', t)
  roman = ROMAN_SEASONS.get(season, '').lower()
  patterns = [
    u'season\\s*0*{}\\b'.format(season),
    u'\\b{}nd\\s+season\\b'.format(season) if season == 2 else u'\\b{}rd\\s+season\\b'.format(season) if season == 3 else u'\\b{}th\\s+season\\b'.format(season),
    u'\\b{}\\s*$'.format(season),
    u'第{}期|第{}シリーズ'.format(season, season),
  ]
  if roman:
    patterns.append(u'(?:^|\\s|[^\\w]){}(?:\\s|$|[^\\w])'.format(re.escape(roman)))
  for p in patterns:
    if re.search(p, t):  return True
  return False

def score_candidate(node, primary, alts, season, year, movie, rank_index, has_tv_candidate=True, penalize_year_mismatch=True):
  """ Score a MAL search candidate from 0..100.
  """
  title_romaji = to_unicode(Dict(node, 'title'))
  title_en     = to_unicode(Dict(node, 'alternative_titles', 'en'))
  title_ja     = to_unicode(Dict(node, 'alternative_titles', 'ja'))
  synonyms     = Dict(node, 'alternative_titles', 'synonyms', default=[]) or []
  all_titles   = [t for t in [title_romaji, title_en, title_ja] + [to_unicode(x) for x in synonyms] if t]

  norm_primary = normalize_compare(primary)
  norm_alts    = [normalize_compare(a) for a in alts if a]
  norm_queries = [q for q in [norm_primary] + norm_alts if q]

  score = 60 - min(rank_index * 3, 25)
  exact_match = False
  prefix_match = False
  contains_match = False
  for cand in all_titles:
    nc = normalize_compare(cand)
    if not nc:  continue
    for nq in norm_queries:
      if nc == nq:               exact_match = True
      elif nc.startswith(nq):    prefix_match = True
      elif nq in nc or nc in nq: contains_match = True

  if exact_match:      score = score + 32
  elif prefix_match:   score = score + 22
  elif contains_match: score = score + 16

  # Media type alignment (in HamaTV, don't penalize movies when all results are movies)
  mtype = to_unicode(Dict(node, 'media_type')).lower()
  if movie:
    if mtype == 'movie':                 score = score + 18
    elif mtype in ('tv', 'ona', 'ova'):  score = score - 18
  else:
    if mtype in ('tv', 'ona', 'ova'):    score = score + 10
    elif mtype == 'movie':               score = score + (-12 if has_tv_candidate else 10)

  # Year alignment (avoid penalizing when year only came from an old match during Fix Match)
  start_date = to_unicode(Dict(node, 'start_date'))
  node_year = start_date[:4] if len(start_date) >= 4 else ''
  if year and node_year:
    if node_year == str(year):    score = score + 10
    elif penalize_year_mismatch:  score = score - 6

  # Season alignment
  if season:
    season_hit = False
    for t in all_titles:
      if matches_season(t, season):
        season_hit = True
        break
    if season_hit:  score = score + 14
    else:           score = score - 10

  return max(1, min(100, int(score)))

### Functions ###
def Search(results, media, lang, manual, movie):
  """ Search MyAnimeList API v2 for a series or movie. Returns best score (0..100).
  """
  Log.Info("=== MyAnimeList.Search() ===".ljust(157, '='))
  if not has_client_id():
    Log.Info("No MAL Client ID configured - skipping MyAnimeList.Search()")
    return 0

  orig_title = media.name if movie else media.show
  if not orig_title:  return 0

  primary, alts, season, title_year = FormatSearchTitle(orig_title)
  year = title_year
  penalize_year_mismatch = bool(title_year)
  if not year and media.year and not manual:
    year = str(media.year)
    penalize_year_mismatch = True

  # During Fix Match (manual=True), Plex passes the previously matched title/year instead of the folder name.
  # Check the actual folder name on disk to recover season hints and fallback queries if they differ.
  folder_queries = []
  if manual:
    try:
      media_dir = GetMediaDir(media, movie)
      folder_name = os.path.basename(media_dir.rstrip('/\\')) if media_dir else ''
    except Exception:
      folder_name = ''
    if folder_name:
      f_primary, f_alts, f_season, f_year = FormatSearchTitle(folder_name)
      norm_p = normalize_compare(primary)
      folder_titles = [normalize_compare(x) for x in [f_primary] + f_alts if x]
      overlaps = False
      for ft in folder_titles:
        if norm_p and ft and (norm_p == ft or norm_p in ft or ft in norm_p):
          overlaps = True
          break
      if overlaps:
        if not season and f_season:  season = f_season
        if not year and f_year:
          year = f_year
          penalize_year_mismatch = True
      for fq in [f_primary] + f_alts[:2]:
        if fq and fq.lower() not in [x.lower() for x in [primary] + alts + folder_queries]:
          folder_queries.append(fq)

  Log.Info("orig_title: '{}', primary: '{}', alts: {}, folder_queries: {}, season: {}, year: {}, manual: {}".format(
    to_utf8(orig_title), to_utf8(primary), [to_utf8(a) for a in alts], [to_utf8(f) for f in folder_queries], season, year, manual))

  headers = get_headers()
  queries_to_try = [q for q in [primary] + alts[:2] + folder_queries[:2] if q]
  if not queries_to_try:  return 0

  candidates = {}
  order = []
  for q in queries_to_try:
    encoded_q = url_quote(q)
    search_url = append_nsfw(MYANIMELIST_URL_SEARCH.format(title=encoded_q))
    Log.Info("MAL Search URL: {}".format(search_url))
    try:
      resp = JSON.ObjectFromString(HTTP.Request(search_url, headers=headers, cacheTime=CACHE_1HOUR, timeout=30).content)
    except Exception as e:
      Log.Error("MyAnimeList.Search() request failed for '{}': {}".format(to_utf8(q), e))
      continue
    for item in Dict(resp, 'data', default=[]) or []:
      node = Dict(item, 'node')
      mal_id = str(Dict(node, 'id'))
      if mal_id and mal_id not in candidates:
        candidates[mal_id] = node
        order.append(mal_id)
    # If primary query already returned good results and no season>1 or manual Fix Match, don't burn extra calls
    if candidates and not manual and not (season and season > 1):
      break

  best_score = 0
  scored = []
  has_tv_candidate = False
  for n in candidates.values():
    if to_unicode(Dict(n, 'media_type')).lower() in ('tv', 'ona', 'ova'):
      has_tv_candidate = True
      break
  score_alts = alts + folder_queries
  for idx, mal_id in enumerate(order):
    node = candidates[mal_id]
    score = score_candidate(node, primary, score_alts, season, year, movie, idx, has_tv_candidate, penalize_year_mismatch)
    display_title = GetPreferredTitle(node)
    start_date = to_unicode(Dict(node, 'start_date'))
    result_year = int(start_date[:4]) if len(start_date) >= 4 and start_date[:4].isdigit() else media.year
    scored.append((score, mal_id, display_title, result_year))

  scored.sort(key=lambda x: -x[0])
  for score, mal_id, display_title, result_year in scored:
    results.Append(MetadataSearchResult(
      id="mal-{}".format(mal_id),
      name=u"{} [mal-{}]".format(display_title, mal_id),
      year=result_year,
      lang=lang,
      score=score
    ))
    Log.Info("[+] score: {:>3}, mal_id: {:>6}, title: '{}', year: {}".format(score, mal_id, to_utf8(display_title), result_year))
    if score > best_score:  best_score = score

  Log.Info("best_score: {}".format(best_score))
  return best_score

def ResolveAniDBId(mal_id, anidb_titles_db):
  """ Resolve a MAL ID to its corresponding AniDB ID using AniDBTitlesDB so AnimeLists,
      TheTVDB, AniDB, and TheMovieDb can supply episode titles, summaries, and thumbnails.
  """
  if not mal_id or not str(mal_id).isdigit() or anidb_titles_db is None or not has_client_id():
    return ""

  detail_url = append_nsfw(MYANIMELIST_URL_DETAILS.format(id=mal_id))
  try:
    data = JSON.ObjectFromString(HTTP.Request(detail_url, headers=get_headers(), cacheTime=MYANIMELIST_CACHE_TIME, timeout=60).content)
  except Exception as e:
    Log.Error("MyAnimeList.ResolveAniDBId() failed for mal-{}: {}".format(mal_id, e))
    return ""
  if not data:  return ""

  raw_candidates = []
  for val in [Dict(data, 'title'), Dict(data, 'alternative_titles', 'ja'), Dict(data, 'alternative_titles', 'en')]:
    uval = to_unicode(val).strip()
    if uval:  raw_candidates.append(uval)
  for syn in Dict(data, 'alternative_titles', 'synonyms', default=[]) or []:
    usyn = to_unicode(syn).strip()
    if usyn:  raw_candidates.append(usyn)
  if not raw_candidates:  return ""

  exact_set   = set([c.lower() for c in raw_candidates])
  norm_set    = set([normalize_compare(c) for c in raw_candidates if normalize_compare(c)])
  compact_set = set([n.replace(' ', '') for n in norm_set if n.replace(' ', '')])

  norm_match    = ""
  compact_match = ""
  for anime in anidb_titles_db:
    aid = anime.get('aid', '')
    if not aid:  continue
    for title_el in anime:
      t_text = to_unicode(title_el.text).strip()
      if not t_text:  continue
      if t_text.lower() in exact_set:
        Log.Info("MyAnimeList.ResolveAniDBId(mal-{}) -> exact match anidb-{} ('{}')".format(mal_id, aid, to_utf8(t_text)))
        return str(aid)
      norm_t = normalize_compare(t_text)
      if not norm_match and norm_t in norm_set:
        norm_match = str(aid)
      elif not compact_match and norm_t.replace(' ', '') in compact_set:
        compact_match = str(aid)

  if norm_match:
    Log.Info("MyAnimeList.ResolveAniDBId(mal-{}) -> normalized match anidb-{}".format(mal_id, norm_match))
    return norm_match
  if compact_match:
    Log.Info("MyAnimeList.ResolveAniDBId(mal-{}) -> compact match anidb-{}".format(mal_id, compact_match))
    return compact_match
  Log.Info("MyAnimeList.ResolveAniDBId(mal-{}) -> no AniDB match found".format(mal_id))
  return ""

def GetMetadata(myanimelistIds, media_type, dict_AniDB):
  Log.Info("=== MyAnimeList.GetMetadata() ===".ljust(157, '='))
  MainMALid = ""
  ### Skip if Api client ID has not been initialized
  if not has_client_id():
    Log.Info("No api key found - Prefs['MalApiClientID']: '{}'".format(get_pref('MalApiClientID', '')))
    ### If Mal id list exist, return first random id from first found season
    if Dict(myanimelistIds, 'seasons'):
      for season in sorted(Dict(myanimelistIds, 'seasons'), key=natural_sort_key):
        MainMALid = str(Dict(myanimelistIds, 'seasons', season)[0])
        Log.Debug("Selected MainMALid: '{}'".format(MainMALid)); break
    return {}, MainMALid

  ### Setup variables for api call
  headers, return_result = get_headers(), {}
  ### Each anidb season/entry might have multiple related MAL ids. Iterate through all of them and make a 'sophisticated' guess, which one is the main entry
  for season in sorted(Dict(myanimelistIds, 'seasons'), key=natural_sort_key):
    best_match, best_score = {}, -1
    season_mal_id_list = Dict(myanimelistIds, 'seasons', season)
    Log.Debug("Season: {}, MAL id list: {}".format(season, DictString(season_mal_id_list, 4)))
    for myanimelistId in sorted(season_mal_id_list, key=natural_sort_key):
      parsed_response, current_score = {}, 0
      detailUrl = append_nsfw(MYANIMELIST_URL_DETAILS.format(id=myanimelistId))
      Log.Info("=== MAL ID: {} ===".ljust(157, '=').format(myanimelistId))
      Log.Info("URL : " + str(detailUrl))
      try:                    json = JSON.ObjectFromString(HTTP.Request(detailUrl, headers=headers, sleep=2.0, cacheTime=MYANIMELIST_CACHE_TIME, timeout=60).content)
      except Exception as e:  Log.Error("No Detail Information were available " + str(e));  continue
      ### Parse json data
      if json:
        parsed_id = Dict(json, "id")
        if parsed_id:
          SaveDict(str(parsed_id), parsed_response, "id")
          Log.Debug("ID: " + str(parsed_id))
        
        parsed_title = GetPreferredTitle(json)
        raw_title    = to_unicode(Dict(json, "title"))
        orig_ja      = to_unicode(Dict(json, "alternative_titles", "ja"))
        if parsed_title:
          SaveDict(parsed_title, parsed_response, "title")
          SaveDict(0, parsed_response, "language_rank")
          if orig_ja or raw_title:
            SaveDict(orig_ja or raw_title, parsed_response, "original_title")
          Log.Debug("Title: " + to_utf8(parsed_title))
          anidb_orig = to_unicode(Dict(dict_AniDB, 'original_title'))
          if anidb_orig and (anidb_orig == raw_title or anidb_orig == parsed_title): current_score += 2
          elif anidb_orig and (anidb_orig in raw_title or anidb_orig in parsed_title): current_score += 1
        
        parsed_summary = Dict(json, "synopsis")
        if parsed_summary:
          cleaned_summary = re.sub(re.compile('<.*?>'), '', to_unicode(parsed_summary))
          SaveDict(cleaned_summary, parsed_response, "summary")
          Log.Debug("Summary: " + to_utf8(cleaned_summary))
        
        parsed_rating = Dict(json, "mean")
        if parsed_rating:
          SaveDict(float(parsed_rating), parsed_response, "rating")
          Log.Debug("Rating: " + str(parsed_rating))
        
        parsed_content_rating = Dict(json, "rating")
        if parsed_content_rating:
          content_rating_value = Dict(RATING_VALUES, parsed_content_rating)
          SaveDict(str(content_rating_value), parsed_response, "content_rating")
          Log.Debug("Content Rating: " + str(content_rating_value))
        
        parsed_start_date = Dict(json, "start_date")
        if parsed_start_date:
          SaveDict(parsed_start_date, parsed_response, "originally_available_at")
          Log.Debug("Release date: " + str(parsed_start_date))
          if to_unicode(Dict(dict_AniDB, 'originally_available_at')) in to_unicode(parsed_start_date): current_score += 1

        parsed_duration = Dict(json, "average_episode_duration")
        if parsed_duration and str(parsed_duration).isdigit() and int(parsed_duration) > 0:
          SaveDict(int(parsed_duration) * 1000, parsed_response, "duration")
          Log.Debug("Duration (ms): " + str(int(parsed_duration) * 1000))

        # Prefer main_picture + large resolution posters with medium fallback
        picture_entries = []
        main_pic = Dict(json, "main_picture")
        if main_pic:  picture_entries.append(main_pic)
        parsed_pictures = Dict(json, "pictures")
        if parsed_pictures and len(parsed_pictures) > 0:
          picture_entries.extend(parsed_pictures)
        for picture_entry in picture_entries:
          poster_file_url = to_utf8(Dict(picture_entry, "large") or Dict(picture_entry, "medium"))
          if not poster_file_url:  continue
          poster_file_name = poster_file_url.split("/")[-1]
          poster_entry_value = ( os.path.join('MyAnimeList', 'poster', poster_file_name), poster_rank('MyAnimeList', 'posters'), None)
          SaveDict(poster_entry_value, parsed_response, 'posters', poster_file_url)
          Log.Debug("Cover: " + str(poster_file_name))
        
        parsed_studios = Dict(json, "studios")
        if parsed_studios:
          studio = u", ".join(to_unicode(Dict(x, "name")) for x in parsed_studios)
          SaveDict(studio, parsed_response, "studio")
          Log.Debug("Studios: " + to_utf8(studio))
        
        parsed_genres = Dict(json, "genres")
        for genre in parsed_genres if parsed_genres and len(parsed_genres) > 0 else []:
          genre_name = to_unicode(Dict(genre, "name"))
          SaveDict([genre_name], parsed_response, "genres")
          Log.Debug("Genres: " + to_utf8(genre_name))

        parsed_media_type = Dict(json, "media_type")
        if parsed_media_type:
          if str(parsed_media_type) == str(media_type): current_score += 2
          elif str(parsed_media_type) == str("ova"): current_score += 1
        
        ### Check the result of data compare to anidb and replace the selection if better result
        Log.Debug("Mal id: {}, Compare score: {}".format(myanimelistId, current_score))
        if current_score > best_score:
          best_score = current_score
          best_match = parsed_response

      ### In case there is multiple entries to fetch, Sleep between to prevent overload on mal api
      if len(season_mal_id_list) > 2: time.sleep(1)
    
    if Dict(best_match, "id"):
      ### Save best match data on season level
      SaveDict(Dict(best_match, 'summary'), return_result, 'seasons', season, 'summary')
      SaveDict(Dict(best_match, 'title'), return_result, 'seasons', season, 'title')
      SaveDict(Dict(best_match, 'posters'), return_result, 'seasons', season, 'posters')
      ### Save first found best match data on series level
      if not Dict(return_result, "id"):
        UpdateDict(return_result, best_match)
        MainMALid = Dict(best_match, 'id')
        Log.Debug("Selected MainMALid: '{}'".format(MainMALid))

  Log.Info("MyAnimeList_dict: {}".format(DictString(return_result, 4)))
  Log.Info("--- return ---".ljust(157, '-'))
  return return_result, MainMALid
