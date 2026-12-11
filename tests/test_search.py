# -*- coding: utf-8 -*-
''' Offline tests of HAMA's search, run outside Plex:  python -m unittest discover -s tests -v
    Needs Python 2.7 and lxml, as Plex's plug-in framework has. tests/data holds small extracts of the AniDB titles and Anime-Lists files.
'''
import os
import unittest

import plex_framework

CODE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'Contents', 'Code')
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')
plex_framework.install(CODE)

from lxml import etree
import AniDB
import AnimeLists
import MyAnimeList
import TheTVDBv2
import TheTVDBv4
hama = plex_framework.load('hama', '__init__.py')

AniDB.AniDBTitlesDB     = etree.parse(os.path.join(DATA, 'anime-titles.xml')).getroot()
AnimeLists.AniDBTVDBMap = etree.parse(os.path.join(DATA, 'anime-list-master.xml')).getroot()

class Results(list):
  ''' The search results container Plex passes to an agent '''
  def Append(self, result):  self.append(result)

class Media(object):
  ''' What Plex passes to a TV show search: the folder title, and seasons > episodes > items > parts > file '''
  def __init__(self, show, seasons):
    self.show = self.title = self.name = show
    self.year = self.filename = None
    part, item, episode, season = type('Part', (), {})(), type('Item', (), {})(), type('Episode', (), {})(), type('Season', (), {})()
    part.file, item.parts, episode.items, season.episodes = os.path.join(os.sep, 'tv', show, 'episode.mkv'), [part], [item], {'1': episode}
    self.seasons = dict((str(number), season) for number in seasons)

def search(show, seasons, module=hama):
  results = Results()
  module.Search(results, Media(show, seasons), 'en', False, False)
  return sorted(results, key=lambda result: -result.score)

class TestImports(unittest.TestCase):
  def test_every_module_imports(self):
    for filename in sorted(os.listdir(CODE)):
      if filename.endswith('.py') and filename != '__init__.py':  __import__(filename[:-3])

class TestSearch(unittest.TestCase):
  def test_forced_id_in_folder_name(self):
    top = search('Sousou no Frieren [tvdb-424536]', [2])[0]
    self.assertEqual((top.id, top.score), ('tvdb-424536', 100))

  def test_season_1_folder_matches_anidb(self):
    top = search('Sousou no Frieren', [1])[0]
    self.assertEqual((top.id, top.score), ('anidb-17617', 100))

  def test_tvdb_search_in_use_has_an_api_key(self):
    ''' #610: Search() called TheTVDBv4 while its API key was still 'TODO', so every TVDB call failed '''
    called, original = [], (TheTVDBv2.Search, TheTVDBv4.Search)
    TheTVDBv2.Search = lambda *args: called.append(TheTVDBv2) or 0
    TheTVDBv4.Search = lambda *args: called.append(TheTVDBv4) or 0
    try:      search('Sousou no Frieren', [2])
    finally:  TheTVDBv2.Search, TheTVDBv4.Search = original
    self.assertEqual(len(called), 1)
    self.assertNotIn(called[0].TVDB_API_KEY, ('', 'TODO'), '{} is used for TVDB search but has no API key'.format(called[0].__name__))

  def test_later_season_folder_matches_tvdb_through_anidb_titles(self):
    ''' #609: TheTVDB has no title search any more, so a season 2+ folder is matched through the AniDB titles '''
    for show, season, tvdbid in (('Sousou no Frieren', 2, '424536'), ('Oshi no Ko', 3, '421069'), ('Re ZERO Starting Life in Another World 2016', 4, '305089')):
      results = search(show, [season], TheTVDBv2)
      self.assertTrue(results, show)
      self.assertEqual(results[0].id, 'tvdb-' + tvdbid, show)

  def test_season_1_folder_gets_no_tvdb_results(self):
    ''' AniDB.Search() already searched the same titles for it, with AniDB numbering '''
    self.assertEqual(search('Sousou no Frieren', [1], TheTVDBv2), [])

  def test_forced_mal_id_in_folder_name(self):
    top = search('Katainaka no Ossan [mal-61897]', [1])[0]
    self.assertEqual((top.id, top.score), ('mal-61897', 100))

  def test_mal_format_search_title_samples(self):
    cases = [
      ('Katainaka no Ossan, Kensei ni Naru (From Old Country Bumpkin to Master Swordsman) (Season 02)', 'Katainaka no Ossan, Kensei ni Naru', 2, None),
      ('Yofukashi no Uta S01 1080p WEBRip 10 bits DD+ x265-EMBER', 'Yofukashi no Uta', 1, None),
      ('Your Forma [BD][1080p][HEVC 10bit x265][Dual Audio][Tenrai-Sensei]', 'Your Forma', None, None),
      ('Tsubasa RESERVoir CHRoNiCLE (2005) [BD 1080p HEVC OPUS|AAC] [Dual-Audio] [V2]', 'Tsubasa RESERVoir CHRoNiCLE', None, '2005'),
      (u'コードギアス 反逆のルルーシュ R2', u'コードギアス 反逆のルルーシュ R2', None, None),
      ('Senkou no Hathaway 2', 'Senkou no Hathaway 2', None, None),
    ]
    for raw, expected_primary, expected_season, expected_year in cases:
      primary, alts, season, year = MyAnimeList.FormatSearchTitle(raw)
      self.assertEqual(primary, expected_primary, raw)
      self.assertEqual(season, expected_season, raw)
      self.assertEqual(year, expected_year, raw)
      self.assertTrue(len(primary) <= 64, raw)

  def test_mal_preferred_title_language(self):
    node = {'title': 'Yofukashi no Uta', 'alternative_titles': {'en': 'Call of the Night; Song of the Nightwalkers', 'ja': u'よふかしのうた'}}
    orig_prefs = dict(Prefs)
    try:
      Prefs['MalTitleLanguage'] = 'English'
      self.assertEqual(MyAnimeList.GetPreferredTitle(node), 'Call of the Night')
      Prefs['MalTitleLanguage'] = 'Japanese'
      self.assertEqual(MyAnimeList.GetPreferredTitle(node), u'よふかしのうた')
    finally:
      Prefs.clear()
      Prefs.update(orig_prefs)

  def test_mal_search_is_prioritized_first(self):
    called = []
    orig = (MyAnimeList.Search, AniDB.Search, TheTVDBv2.Search)
    MyAnimeList.Search = lambda results, media, lang, manual, movie: called.append('MAL') or 95
    AniDB.Search       = lambda results, media, lang, manual, movie: (called.append('AniDB') or 100, 1)
    TheTVDBv2.Search   = lambda results, media, lang, manual, movie: called.append('TVDB') or 100
    try:      search('Your Forma', [1])
    finally:  MyAnimeList.Search, AniDB.Search, TheTVDBv2.Search = orig
    self.assertEqual(called, ['MAL'])

if __name__ == '__main__':
  unittest.main()
