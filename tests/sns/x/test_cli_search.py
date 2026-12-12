"""search and quotes through the real CLI and a scripted Aside (P2 R8: the app's search and quotes requests)."""
import json
import time

import pytest

from tests.sns.x.scenes import known_tab, queries, query_result, run
from tests.sns.support.cli import more_line

RATE = {'x-rate-limit-limit': '50', 'x-rate-limit-remaining': '49', 'x-rate-limit-reset': str(int(time.time()) + 900)}
A = {'__typename': 'User', 'rest_id': '1000000001', 'core': {'screen_name': 'author_a', 'name': 'A'}}


def tweet(ident, **extra):
    return {'__typename': 'Tweet', 'rest_id': ident, 'core': {'user_results': {'result': A}},
            'legacy': {'full_text': f'post {ident}', 'created_at': 'Thu Oct 15 10:00:00 +0000 2026'}, **extra}


def results(items, bottom='CUR1'):
    entries = []
    for node in items:
        key = 'user_results' if node['__typename'] == 'User' else 'tweet_results'
        entries.append({'entryId': f'x-{node["rest_id"]}', 'content': {'itemContent': {key: {'result': node}}}})
    if bottom:
        entries.append({'entryId': 'cursor-bottom-1', 'content': {'cursorType': 'Bottom', 'value': bottom}})
    return query_result({'data': {'search_by_raw_query': {'search_timeline': {'timeline': {'instructions': [
        {'type': 'TimelineAddEntries', 'entries': entries}]}}}}}, headers=RATE)


def query_args(browser):
    return [c['args'] for c in queries(browser)]


def test_search_passes_the_query_as_typed_with_the_apps_variables(browser):
    known_tab(browser).respond('x.query', results([tweet('1')]))
    code, out, _ = run(browser, 'search', 'claude code -is:retweet lang:en')
    assert code == 0, out
    [args] = query_args(browser)
    assert args['name'] == 'SearchTimeline'
    assert args['variables'] == {'rawQuery': 'claude code -is:retweet lang:en', 'count': 20, 'querySource': 'typed_query',
                                 'product': 'Top', 'withGrokTranslatedBio': True,
                                 'withQuickPromoteEligibilityTweetFields': False}
    assert out.splitlines()[0].startswith('x search · type=posts · sort=top · 1 shown · stopped=limit_reached')


def test_latest_media_and_accounts_choose_their_product(browser):
    for args, product in ((['--sort', 'latest'], 'Latest'), (['--type', 'media'], 'Media'), (['--type', 'accounts'], 'People')):
        node = A if product == 'People' else tweet('2')
        known_tab(browser).respond('x.query', results([node], bottom=None))
        code, out, _ = run(browser, 'search', 'ai', *args)
        assert code == 0, out
        sent = query_args(browser)[-1]['variables']
        assert sent['product'] == product and sent['withGrokTranslatedBio'] is (product == 'People')


def test_a_search_with_since_and_until_read_to_its_end_closes_its_window(browser):
    known_tab(browser).respond('x.query', results([tweet('3')])).respond('x.query', results([], bottom=None))
    code, out, _ = run(browser, 'search', 'topic since:2026-10-12 until:2026-10-19', '--sort', 'latest', '--limit', '50')
    assert code == 0, out
    assert out.splitlines()[1] == "window 2026-10-12..2026-10-19 X's own days · closed (server-filtered)"


def test_the_search_limit_before_any_result_is_exit_10(browser):
    reset = int(time.time()) + 700
    known_tab(browser).respond('x.query', query_result('{"errors":[{"code":88}]}', status=429, headers={
        'x-rate-limit-limit': '50', 'x-rate-limit-remaining': '0', 'x-rate-limit-reset': str(reset)}))
    code, out, _ = run(browser, 'search', 'ai')
    envelope = json.loads(out)
    assert code == 10 and envelope['error'] == 'scope_limit' and envelope['limit']['scope'] == 'SearchTimeline' and envelope['limit']['reset'] == reset


def test_quotes_ask_the_way_the_quotes_screen_does(browser):
    quoted = tweet('9')
    known_tab(browser).respond('x.query', results([tweet('4', quoted_status_result={'result': quoted})]))
    code, out, _ = run(browser, 'quotes', 'https://x.com/author_a/status/9', '--chars', '0')
    assert code == 0, out
    [args] = query_args(browser)
    assert args['variables']['rawQuery'] == 'quoted_tweet_id:9 OR url:"status/9/video" OR url:"status/9/photo"'
    assert args['variables']['querySource'] == 'tdqt' and args['variables']['product'] == 'Top'
    assert 'quoting: @author_a' in out


def test_empty_search_text_is_refused(browser):
    code, out, _ = run(browser, 'search', '  ')
    assert code == 2 and browser.calls() == []


@pytest.mark.parametrize('flag', ['--since', '--until'])
def test_account_search_refuses_date_filters_before_requests(browser, flag):
    code, out, _ = run(browser, 'search', 'ai', '--type', 'accounts', flag, '2026-10-12')
    assert code == 2 and json.loads(out)['error'] == 'argument' and browser.calls() == []


def test_the_search_limit_after_some_results_is_a_resumable_stop(browser):
    """The window of an operation running out after records: exit 0, stopped=rate_limited, a more: line (S2)."""
    reset = int(time.time()) + 700
    known_tab(browser).respond('x.query', results([tweet('5')]))
    browser.respond('x.query', query_result('{"errors":[{"code":88}]}', status=429, headers={
        'x-rate-limit-limit': '50', 'x-rate-limit-remaining': '0', 'x-rate-limit-reset': str(reset)}))
    code, out, _ = run(browser, 'search', 'ai', '--limit', '40')
    assert code == 0, out
    assert 'stopped=rate_limited' in out.splitlines()[0] and 'limit SearchTimeline resets' in out.splitlines()[0]
    assert more_line(out).startswith('more: ')


def test_since_and_until_options_are_sent_as_xs_own_operators_and_close_the_window(browser):
    """P5: every dated read takes --since/--until; X search sends them as since:/until: (X filters, X's days)."""
    known_tab(browser).respond('x.query', results([tweet('3')])).respond('x.query', results([], bottom=None))
    code, out, _ = run(browser, 'search', 'topic', '--since', '2026-10-12', '--until', '2026-10-19', '--sort', 'latest',
                       '--limit', '50')
    assert code == 0, out
    assert query_args(browser)[0]['variables']['rawQuery'] == 'topic since:2026-10-12 until:2026-10-19'
    assert out.splitlines()[1] == "window 2026-10-12..2026-10-19 X's own days · closed (server-filtered)"
    known_tab(browser).respond('x.query', results([tweet('4')], bottom=None))
    code, out, _ = run(browser, 'search', 'topic', '--since', '2026-10-12')
    assert code == 0 and query_args(browser)[-1]['variables']['rawQuery'] == 'topic since:2026-10-12'


def test_a_date_option_beside_a_date_operator_in_the_query_is_refused(browser):
    known_tab(browser)
    for query, flag in (('topic since:2026-10-01', '--since'), ('topic until_time:1790000000', '--until')):
        code, out, _ = run(browser, 'search', query, flag, '2026-10-12')
        assert code == 2 and 'since:' in json.loads(out)['message'], out
    assert queries(browser) == []


def test_a_dated_search_without_a_limit_reads_one_page_and_offers_more(browser):
    """E14: unlike Threads, Facebook and Naver, X takes the dates as its own since:/until: operators in the query, so a
    dated search is an ordinary search: one page, then more: (its help names no read to the end)."""
    known_tab(browser).respond('x.query', results([tweet('3')], bottom='CUR2'))
    code, out, _ = run(browser, 'search', 'topic', '--since', '2026-10-12')
    assert code == 0 and len(query_args(browser)) == 1 and more_line(out), out
