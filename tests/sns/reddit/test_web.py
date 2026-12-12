"""reddit/web at its interface: classification, targets, the read allow-list and request shapes, the limit headers,
records and comment-tree reading (fixtures classify, targets, routes, records_*, tree, paging, limits). Expected values
name only the fields a case is about."""
import pytest

from sns.errors import SnsError
from sns.reddit import web
from tests.sns.reddit.scene import fixture
from tests.sns.support.policies import POLICIES

P3_EXPECTS = ('listing', 'thing:t2', 'thing:t5', 'me', 'post_pair', 'duplicates', 'rules', 'morechildren', 'wiki_page',
              'wiki_index', 'moderators')


def subset(expected, actual, path='$'):
    if isinstance(expected, dict):
        assert isinstance(actual, dict), f'{path}: {actual!r}'
        for key, value in expected.items():
            assert key in actual, f'{path}.{key} missing'
            subset(value, actual[key], f'{path}.{key}')
    elif isinstance(expected, list) and expected and isinstance(expected[0], dict):
        assert isinstance(actual, list) and len(actual) == len(expected), f'{path}: {actual!r}'
        for index, (e, a) in enumerate(zip(expected, actual)):
            subset(e, a, f'{path}[{index}]')
    else:
        assert expected == actual, f'{path}: expected {expected!r}, got {actual!r}'


CLASSIFY = fixture('classify.json')
CASES = [c for c in CLASSIFY['cases'] + CLASSIFY['after_recon']['cases'] if c['expect'] in P3_EXPECTS]
OUTCOMES = {'blocked': 'blocked', 'login': 'login', 'unavailable': 'unavailable', 'empty': 'empty', 'failed': 'failed'}


@pytest.mark.parametrize('case', CASES, ids=lambda c: c['name'])
def test_classify(case):
    want = case['outcome']
    try:
        web.classify(case['envelope'], case['expect'], personal=case.get('personal', False),
                     wiki=case['expect'].startswith('wiki'))
        got = {'outcome': 'ok'}
    except SnsError as error:
        got = {'outcome': OUTCOMES[error.kind], 'reason': error.reason, 'message': error.message, 'fix': error.fix,
               'seconds': error.details.get('seconds')}
    assert got['outcome'] == want['outcome']
    if want['outcome'] in ('blocked', 'unavailable') and 'reason' in want:
        assert got['reason'] == want['reason']
    if 'block_seconds' in want:  # a 429 holds for Reddit's reset when it gave a usable one, else for the policy's time
        assert (got['seconds'] if got['seconds'] is not None else POLICIES['reddit'].hold_seconds) == want['block_seconds']
    if 'message_contains' in want:
        assert want['message_contains'] in got['message']
    if 'message_excludes' in want:
        assert want['message_excludes'] not in got['message']


@pytest.mark.parametrize('case', fixture('targets.json')['cases'], ids=lambda c: c['input'] or '(empty)')
def test_targets(case):
    if case.get('refused'):
        with pytest.raises(SnsError) as caught:
            web.parse_target(case['input'])
        assert caught.value.kind == 'argument'
        return
    target = web.parse_target(case['input'])
    subset(case['target'], {'kind': target.kind, 'sub': target.sub, 'post_id': target.post_id,
                            'comment_id': target.comment_id, 'user': target.user, 'url': target.url, 'page': target.page,
                            'feed': target.feed})


def test_each_command_takes_the_target_kinds_the_fixture_lists():
    """targets.json commands.accepts is the table the commands check their target against (it once disagreed with the
    code for related and wiki)."""
    assert {name: list(kinds) for name, kinds in web.ACCEPTS.items()} == fixture('targets.json')['commands']['accepts']


@pytest.mark.parametrize('value, command', [
    ('https://www.reddit.com/r/example/comments/aaa1/t/', 'post'), ('https://redd.it/aaa1', 'post'),
    ('https://www.reddit.com/r/example/s/AbC123', 'post'), ('https://www.reddit.com/r/example/', 'sub'),
    ('https://www.reddit.com/user/example_user/', 'profile'), ('https://www.reddit.com/r/example/wiki/faq', 'wiki'),
    ('reddit.com/r/example/', 'sub')])
def test_a_reddit_link_names_the_command_that_opens_it(value, command):
    assert web.locate(value) == (command, value)


@pytest.mark.parametrize('value', ['r/example', 'aaa1', 'u/example_user', 'https://x.com/jack/status/20',
                                   'https://evil.example/r/example/', 'https://www.reddit.com/nonsense/', '', None])
def test_what_is_not_a_reddit_link_belongs_to_no_command(value):
    assert web.locate(value) is None


ROUTES = fixture('routes.json')


@pytest.mark.parametrize('case', [c for c in ROUTES['paths']['cases']] +
                         [c for c in ROUTES['after_recon']['cases'] if 'path' in c], ids=lambda c: c['path'])
def test_paths(case):
    if case['allowed']:
        assert web.bucket_of(case['path']) == case.get('bucket', 'general')
    else:
        with pytest.raises(SnsError):
            web.bucket_of(case['path'])


def build(case):
    o, target = case['options'], case.get('target')
    surface = case['surface']
    if surface == 'feed':
        return web.route_feed(o['sort'], o.get('time'))
    if surface == 'sub':
        return web.route_listing(web.parse_target(target).sub, o['sort'], after=o.get('after'))
    if surface == 'post':
        t = web.parse_target(target)
        return web.route_post(t.post_id, o['sort'], t.comment_id, o.get('context'))
    if surface == 'morechildren':
        return web.route_morechildren(target, o['children'], o['sort'])
    if surface == 'subtree':
        return web.route_subtree(target, o['comment'], o['sort'])
    if surface == 'profile':
        return web.route_profile(web.parse_target(target).user, o['type'], o['sort'], o.get('time'))
    if surface == 'search':
        sub = web.parse_target(target).sub if target else None
        return web.route_search_page(o['text'], o['type'], o.get('sort', 'relevance'), sub=sub, nsfw=o.get('nsfw', False))
    if surface == 'related':
        return web.route_related(web.parse_target(target).post_id)
    if surface == 'me':
        return web.route_mine(o['collection'], 'example_viewer')
    if surface in ('about', 'rules'):
        t = web.parse_target(target)
        return web.route_user(t.user) if t.kind == 'user' else (web.route_community if surface == 'about' else web.route_rules)(t.sub)
    if surface == 'me_check':
        return web.route_me()
    raise AssertionError(surface)


@pytest.mark.parametrize('case', ROUTES['requests']['cases'], ids=lambda c: f"{c['surface']}-{c.get('target', '')}")
def test_requests(case):
    request = build(case)
    expected_path = case['path'].replace('/user/me/', '/user/example_viewer/')
    assert (request.path, request.query) == (expected_path, case['query'])
    web.bucket_of(request.path, html=request.html)


@pytest.mark.parametrize('case', [c for c in ROUTES['after_recon']['cases'] if 'url' in c], ids=lambda c: c['url'])
def test_a_share_link_has_a_bucket_of_its_own_that_is_never_measured(case):
    request = web.route_share(case['url'])
    assert request.bucket == case['bucket'] == 'share' and request.measured is False
    assert web.route_feed('best').measured and web.route_wiki_page('example', 'index').bucket == 'wiki'


def records(name):
    data = fixture(name)
    return data['cases'] + data.get('after_recon', {}).get('cases', [])


@pytest.mark.parametrize('case', records('records_posts.json'), ids=lambda c: c['name'])
def test_post_records(case):
    subset(case['record'], web.post(case['raw']))


@pytest.mark.parametrize('case', records('records_comments.json'), ids=lambda c: c['name'])
def test_comment_records(case):
    subset(case['record'], web.comment(case['raw']))


@pytest.mark.parametrize('case', records('records_entities.json'), ids=lambda c: c['name'])
def test_entity_records(case):
    raw = case['raw']
    built = {'t5': lambda: web.community(raw), 't2': lambda: web.user(raw), 'rule': lambda: web.rule(raw),
             't3': lambda: web.post(raw), 'moderator': lambda: web.moderator(raw),
             'wiki_page': lambda: web.wiki_page(raw['subreddit'], raw['page'], raw['data']),
             'wiki_index': lambda: web.wiki_index(raw['subreddit'], raw['data'])}[case['kind']]()
    subset(case['record'], built)


def test_every_record_carries_kind_id_url_and_created_at():
    """The head every record shares, whatever else it holds (plan: records)."""
    built = [web.post({'id': 'a'}), web.comment({'id': 'a', 'link_id': 't3_p'}), web.community({'display_name': 'x', 'id': 'a'}),
             web.user({'name': 'someone', 'id': 'a'}), web.moderator({'name': 'someone', 'id': 't2_a'}),
             web.wiki_page('example', 'index', {'content_md': 'x', 'revision_id': 'r'}),
             web.wiki_index('example', ['index'])]
    for record in built:
        assert {'kind', 'id', 'url', 'created_at'} <= set(record), record['kind']
        assert record['url'].startswith('https://www.reddit.com/')


def test_media_is_numbered_in_the_order_reddit_shows_it_and_a_video_keeps_its_poster():
    gallery = web.post({'id': 'g', 'is_gallery': True,
                        'gallery_data': {'items': [{'media_id': 'b'}, {'media_id': 'gone', 'is_deleted': True},
                                                   {'media_id': 'a', 'caption': 'second'}]},
                        'media_metadata': {'a': {'e': 'Image', 's': {'u': 'https://i.redd.it/a.jpg', 'x': 10, 'y': 20}},
                                           'b': {'e': 'Image', 's': {'u': 'https://i.redd.it/b.jpg', 'x': 30, 'y': 40}}}})
    assert [(m['n'], m['media_id'], m['alt'], m['width']) for m in gallery['media']] == [(1, 'b', '', 30), (2, 'a', 'second', 10)]
    clip = web.post({'id': 'v', 'is_video': True, 'secure_media': {'reddit_video': {'fallback_url': 'https://v.redd.it/c.mp4'}},
                     'preview': {'images': [{'source': {'url': 'https://preview.redd.it/c.jpg', 'width': 640, 'height': 360}}]}})
    assert clip['media'][0]['image_url'] == 'https://preview.redd.it/c.jpg' and clip['media'][0]['video_url'] == 'https://v.redd.it/c.mp4'
    assert web.media_items({'k': {'s': {'u': 'https://i.redd.it/k.png'}}})[0]['n'] == 1
    assert web.media_items({'k': {'e': 'Image'}}) == [], 'an entry with no source takes no number'


@pytest.mark.parametrize('case', fixture('tree.json')['walk']['cases'], ids=lambda c: c['name'])
def test_tree_walk(case):
    raw = case['raw']
    try:
        if isinstance(raw, dict) and 'json' in raw:
            items = web.expansion(raw)
        elif isinstance(raw, list):
            items = web.thread(raw)[1]
        else:
            items = web.expansion({'json': {'errors': [], 'data': {'things': [raw]}}})
        ok = True
    except SnsError as error:
        assert error.kind == 'failed' and error.reason == 'shape_changed'
        ok = False
    assert ok == case['ok']
    if ok and 'things' in case:
        names = [i['record']['id'] if i['type'] == 'comment' else 'more' for i in items]
        assert names == [t for t in case['things'] if not t.startswith('t3_')]


def test_continue_this_thread_is_a_gap_without_ids():
    items = web.expansion({'json': {'errors': [], 'data': {'things': [
        {'kind': 'more', 'data': {'count': 0, 'name': 't1__', 'id': '_', 'parent_id': 't1_abc', 'depth': 2,
                                  'children': []}}]}}})
    assert items == [{'type': 'gap', 'parent': 't1_abc', 'ids': [], 'count': 0}]


@pytest.mark.parametrize('case', fixture('paging.json')['listing']['cases'], ids=lambda c: c['name'])
def test_listing_pages(case):
    listing = {'kind': 'Listing', 'data': {'after': case.get('after'), 'children': [case['child']] if 'child' in case
                                           else []}}
    try:
        found, after = web.page(listing)
        ok = True
    except SnsError:
        ok = False
    assert ok == case['ok']
    if ok and 'id' in case:
        assert found[0]['id'] == case['id']


# --- Reddit's rate-limit headers → a limits.Fact (fixture limits.json) -------------------------------------------

def headers(used, remaining, reset):
    return {'used': used, 'remaining': remaining, 'reset': reset}


def test_valid_headers_state_a_window_the_reset_becomes_an_epoch():
    """valid-headers-update-the-bucket: limit = used + remaining, reset_at = now + seconds-to-reset."""
    fact = web.limit_fact(headers('4', '96.0', '300'), 1000.0)
    assert (fact.limit, fact.remaining, fact.reset_at) == (100.0, 96.0, 1300.0)


@pytest.mark.parametrize('given', [headers('51', None, '299'), headers('51', '-1', '299'), headers('x', '48', 'nan'),
                                   headers('51', 'inf', '299'), headers(True, '48', '299'), headers(None, None, None),
                                   None, {}, 'not a dict'])
def test_unusable_headers_state_no_window(given):
    """invalid-header-values: only a set of three finite non-negative numbers is a statement."""
    assert web.limit_fact(given, 1000.0) is None


def test_a_reset_is_usable_alone_for_a_429():
    assert web.reset_seconds(headers(None, None, '212')) == 212 and web.reset_seconds(headers('1', '1', '-3')) is None
    assert web.reset_seconds(headers('1', '1', 'x')) is None and web.reset_seconds(None) is None


def test_the_policy_is_the_plans_reddit_row():
    from sns.reddit import PLATFORM
    assert PLATFORM.policy == POLICIES['reddit']
    assert (PLATFORM.key, PLATFORM.title, PLATFORM.site, PLATFORM.transport) == ('reddit', 'Reddit', 'reddit.com', 'fetch')
    assert PLATFORM.window.jitter == 600 and PLATFORM.unblock_scope == 'general' and PLATFORM.idle_action is None


NETWORK_403 = ('<!DOCTYPE html><html><head><title>Blocked</title></head><body><h1>whoa there, pardner!</h1>'
               '<p>You\'ve been blocked by network security.</p><p>To continue, log in or use your developer token</p>'
               '</body></html>')


def test_a_network_security_403_is_said_to_answer_the_same_on_a_retry_not_to_be_retried_later():
    """R4 (A14): Reddit answers some paths from this network with an HTML 403 "blocked by network security". It is a
    failed request (exit 6, not a person block), but its message and fix say what it is — this path, from this
    network, the same answer every time — and which other reads may still answer, instead of "retry later"."""
    for body in (NETWORK_403, NETWORK_403.upper()):
        envelope = {'status': 403, 'url': 'https://www.reddit.com/search.json?q=x&raw_json=1', 'body': body,
                    'ratelimit': {}}
        with pytest.raises(SnsError) as caught:
            web.classify(envelope, 'listing')
        error = caught.value
        assert error.kind == 'failed' and error.reason == 'network_path'
        assert 'this network' in error.message and 'path' in error.message
        assert 'same answer' in error.fix and 'retry later' not in error.fix.lower()
        assert all(word in error.fix for word in ('sub --sort top', 'post', 'profile'))


def test_other_html_403s_and_challenges_keep_their_meaning():
    """Only the network-security page changes: a page mentioning js_challenge is still a person block, and any other
    HTML 403 or a 5xx is still a failed request that may pass later."""
    url = 'https://www.reddit.com/r/example/hot.json?raw_json=1'
    with pytest.raises(SnsError) as caught:
        web.classify({'status': 403, 'url': url, 'body': '<html>' + NETWORK_403 + 'js_challenge</html>',
                      'ratelimit': {}}, 'listing')
    assert caught.value.kind == 'blocked' and caught.value.reason == 'challenge'
    for status, body in ((403, '<html>forbidden</html>'), (503, NETWORK_403)):
        with pytest.raises(SnsError) as caught:
            web.classify({'status': status, 'url': url, 'body': body, 'ratelimit': {}}, 'listing')
        assert caught.value.kind == 'failed' and 'retry later' in caught.value.fix.lower(), status


def test_only_the_search_pages_are_read_as_html():
    """B6: the HTML allow-list is the site's search page and a community's; every other page, and a search page asked
    for as JSON, is refused before it is sent."""
    assert web.bucket_of('/search/', html=True) == web.bucket_of('/r/example/search/', html=True) == 'search_page'
    for path in ('/r/example/', '/r/example/hot/', '/search', '/svc/shreddit/x/', '/r/a+b/search/', '/user/x/',
                 '/search/../api/', '/r/example/search/../../api/me/'):
        with pytest.raises(SnsError):
            web.bucket_of(path, html=True)
    with pytest.raises(SnsError):
        web.bucket_of('/search/')
    request = web.route_search_page('a b', 'posts', 'relevance')
    assert request.html and request.path == '/search/' and request.bucket == 'search_page' and request.query['q'] == 'a b'
    assert web.route_search_page('a', 'posts', 'new', sub='example').path == '/r/example/search/'


def test_a_search_page_is_handed_on_only_after_every_failure_was_ruled_out():
    """B6: a search page's HTML reaches the parser only as a 2xx HTML answer; a rate limit, a challenge, the network
    block, a server error, a missing community and any other status mean what they mean for a .json read."""
    url = 'https://www.reddit.com/search/?q=x'
    page = '<!DOCTYPE html><html><body><search-telemetry-tracker></search-telemetry-tracker></body></html>'
    assert web.classify({'status': 200, 'url': url, 'body': page, 'ratelimit': {}}, 'search_page') == page
    cases = (({'status': 429, 'body': page, 'ratelimit': {}}, 'blocked', 'rate_limit'),
             ({'status': 403, 'body': '<html>js_challenge</html>', 'ratelimit': {}}, 'blocked', 'challenge'),
             ({'status': 403, 'body': NETWORK_403, 'ratelimit': {}}, 'failed', 'network_path'),
             ({'status': 503, 'body': page, 'ratelimit': {}}, 'failed', None),
             ({'status': 404, 'body': page, 'ratelimit': {}}, 'unavailable', 'not_found'),
             ({'status': 403, 'body': page, 'ratelimit': {}}, 'failed', None),
             ({'status': 200, 'body': '{"kind": "Listing"}', 'ratelimit': {}}, 'failed', 'shape_changed'),
             ({'status': 200, 'body': '', 'ratelimit': {}}, 'failed', None))
    for envelope, kind, reason in cases:
        with pytest.raises(SnsError) as caught:
            web.classify({'url': url, **envelope}, 'search_page')
        assert (caught.value.kind, caught.value.reason) == (kind, reason), envelope


# --- the search page (B6): handwritten pages in the site's shape (tests/sns/reddit/search_pages.py) ----------------

from tests.sns.reddit import search_pages as pages  # noqa: E402

NEXT = '/svc/shreddit/search/?q=a+b&type=posts&sort=relevance&cursor=eyJ9'


def test_a_posts_page_gives_its_posts_with_what_the_page_shows_and_null_for_the_rest():
    document = pages.page(pages.post('p1', title='Limits & plans', votes=1, vote_word='vote', comments=3,
                                     snippet='Weekly cap went down'), pages.ad(), pages.post('p2', nsfw=True),
                          following=NEXT, side=pages.community('s9', 'elsewhere'))
    records, following = web.search_results(document, 'posts')
    first, second = records
    assert [r['id'] for r in records] == ['t3_p1', 't3_p2'], 'the ad and the side list are not results'
    assert first['url'] == 'https://www.reddit.com/r/example/comments/p1/a_title/'
    assert first['title'] == 'Limits & plans' and first['subreddit'] == 'example'
    assert first['author'] == {'name': 'author_a', 'id': 't2_a1', 'url': 'https://www.reddit.com/user/author_a/'}
    assert first['created_at'] == '2026-12-10T08:00:00+00:00' and first['score'] == 1 and first['num_comments'] == 3
    assert first['excerpt'] == 'Weekly cap went down' and first['text'] is None, 'the page shows an excerpt, not the text'
    assert first['nsfw'] is False and second['nsfw'] is True and second['excerpt'] is None
    for key in ('post_type', 'link_url', 'flair', 'locked', 'pinned', 'media', 'upvote_ratio', 'edited_at'):
        assert first[key] is None, key
    assert following == NEXT and web.search_next_request(following) == (
        '/svc/shreddit/search/', {'q': 'a b', 'type': 'posts', 'sort': 'relevance', 'cursor': 'eyJ9'})


def test_a_comments_page_gives_each_comment_with_its_own_time_votes_and_text():
    records, following = web.search_results(pages.page(pages.comment('c1', post_id='p1', votes=7, post_votes=99)),
                                            'comments')
    [found] = records
    assert found['id'] == 't1_c1' and found['post_id'] == 't3_p1' and found['post_title'] == 'The post'
    assert found['url'] == 'https://www.reddit.com/r/example/comments/p1/the_post/c1/'
    assert found['author']['name'] == 'replier' and found['subreddit'] == 'example'
    assert found['created_at'] == '2026-12-02T09:30:00+00:00', "the comment's time, not its post's"
    assert found['score'] == 7, "the comment's votes, not its post's"
    assert found['text'] == 'First part.\n\nSee [the doc](https://example.com/doc) & more.'
    assert found['parent_id'] is None and found['depth'] is None and following is None
    [hidden], _ = web.search_results(pages.page(pages.comment('c2', votes=None, post_votes=99)), 'comments')
    assert hidden['score'] is None, "a comment showing no votes of its own does not take its post's"


def test_communities_and_people_pages():
    [found], _ = web.search_results(pages.page(pages.community('s1', 'ObsidianMD', visitors=1200)), 'subs')
    assert found['kind'] == 'subreddit' and found['id'] == 't5_s1' and found['name'] == 'ObsidianMD'
    assert found['url'] == 'https://www.reddit.com/r/ObsidianMD/' and found['weekly_visitors'] == 1200
    assert found['text'] == 'A place for notes.' and found['subscribers'] is None and found['nsfw'] is False
    [found], _ = web.search_results(pages.page(pages.person('u1', 'someone', karma=5)), 'users')
    assert found['kind'] == 'user' and found['id'] == 't2_u1' and found['name'] == 'someone' and found['karma'] == 5
    assert found['post_karma'] is None and found['url'] == 'https://www.reddit.com/user/someone/'


def test_no_results_is_empty_and_a_page_without_results_or_that_message_is_a_changed_page():
    with pytest.raises(SnsError) as caught:
        web.search_results(pages.page(empty=True), 'posts')
    assert caught.value.kind == 'empty'
    for document in (pages.page(), pages.page(side=pages.community('s9', 'elsewhere')),
                     pages.page(pages.post('p1').replace('data-testid="post-title"', 'data-testid="other"'))):
        with pytest.raises(SnsError) as caught:
            web.search_results(document, 'posts')
        assert caught.value.kind == 'failed' and caught.value.reason == 'shape_changed'


def test_a_next_address_is_sent_only_when_it_is_a_search_page():
    request = web.route_search_next('/svc/shreddit/r/example/search/', {'q': 'x'}, 'comments')
    assert request.html and request.results == 'comments'
    for path in ('/svc/shreddit/hamburger-menu/', '/api/me/', '/svc/shreddit/search/../../api/'):
        with pytest.raises(SnsError) as caught:
            web.route_search_next(path, {}, 'posts')
        assert caught.value.kind == 'argument'
    with pytest.raises(SnsError):
        web.search_next_request('https://evil.example/svc/shreddit/search/?q=x')


def test_a_comments_score_is_read_inside_the_comment_not_by_the_link_text():
    """The thread link's label may be split by markup; the comment's own votes still end where the post's counter row
    starts (review of S3b)."""
    unit = pages.comment('c1', votes=None, post_votes=99).replace('>Go To Thread<', '><span>Go</span> To Thread<')
    [found], _ = web.search_results(pages.page(unit), 'comments')
    assert found['score'] is None


def test_a_result_ends_where_its_unit_ends():
    """A number outside the last unit (the page's side column) is not that unit's (review of S3b)."""
    unit = pages.post('p1').replace('<faceplate-number number="12" pretty></faceplate-number> votes', '')
    document = pages.page(unit, side='<faceplate-number number="900"></faceplate-number> votes')
    [found], _ = web.search_results(document, 'posts')
    assert found['score'] is None


def test_what_the_page_does_not_show_is_null_not_a_default():
    """No nsfw/spoiler in the context, no author, no description: null, never false, [deleted] or '' (review)."""
    unit = pages.post('p1').replace('&quot;nsfw&quot;: false, &quot;spoiler&quot;: false, ', '')
    unit = unit.replace('&quot;profile&quot;: {&quot;id&quot;: &quot;t2_a1&quot;, &quot;name&quot;: &quot;author_a&quot;}, ', '')
    [found], _ = web.search_results(pages.page(unit), 'posts')
    assert found['nsfw'] is None and found['spoiler'] is None and found['author'] is None, found
    [person], _ = web.search_results(pages.page(pages.person('u1', 'someone')), 'users')
    assert person['text'] is None
    community = pages.community('s1', 'notes').replace('<p data-testid="search-subreddit-desc-text">A place for <b>notes'
                                                       '</b>.</p>', '')
    [place], _ = web.search_results(pages.page(community), 'subs')
    assert place['text'] is None and place['nsfw'] is False


def test_markers_count_only_as_real_attributes_of_the_page():
    """A commented-out "no results" box and a data-view-events attribute are not the page's markers: a page with only
    those is a changed page (exit 6), not an empty search or a result (review of S3b)."""
    for document in (pages.page().replace('<main>', '<main><!-- <div data-testid="search-error-message"></div> -->'),
                     pages.page(pages.post('p1').replace(' view-events="search/view/post"',
                                                         ' data-view-events="search/view/post"'))):
        with pytest.raises(SnsError) as caught:
            web.search_results(document, 'posts')
        assert caught.value.reason == 'shape_changed'


def test_a_next_address_is_sent_as_the_page_named_it_or_refused():
    """Blank values survive; a key named twice cannot be sent as one dict, so the address is refused (review)."""
    path, query = web.search_next_request('/svc/shreddit/search/?q=cap&type=posts&t=&cursor=C')
    assert path == '/svc/shreddit/search/' and query == {'q': 'cap', 'type': 'posts', 't': '', 'cursor': 'C'}
    with pytest.raises(SnsError):
        web.search_next_request('/svc/shreddit/search/?q=one&q=two&cursor=C')


def test_single_quoted_markers_and_only_a_real_src_count():
    """Either quote style marks the same attribute; data-src is not src (review of S3b, second round)."""
    unit = pages.comment('c1', votes=None, post_votes=99).replace('data-testid="search-counter-row"',
                                                                   "data-testid='search-counter-row'")
    [found], _ = web.search_results(pages.page(unit), 'comments')
    assert found['score'] is None
    with pytest.raises(SnsError) as caught:
        web.search_results(pages.page().replace('<main>', "<main><div data-testid='search-error-message'>No</div>"),
                           'posts')
    assert caught.value.kind == 'empty'
    document = pages.page(pages.post('p1')).replace('</main>', '<faceplate-partial data-src="/svc/shreddit/search/'
                                                               '?q=x&amp;cursor=C"></faceplate-partial></main>')
    assert web.search_results(document, 'posts')[1] is None


def test_a_page_whose_next_address_cannot_be_sent_is_a_changed_page():
    """A next address naming a key twice is refused when the page is read, so no saved state can point at it."""
    document = pages.page(pages.post('p1'), following='/svc/shreddit/search/?q=one&q=two&cursor=C')
    with pytest.raises(SnsError) as caught:
        web.search_results(document, 'posts')
    assert caught.value.reason == 'shape_changed'


def test_a_result_without_its_title_or_community_is_a_changed_page():
    """A post's title and community, a comment's community, are always on the page: missing, the page changed."""
    for unit, kind in ((pages.post('p1').replace('&quot;title&quot;: &quot;A title&quot;', '&quot;x&quot;: 1'), 'posts'),
                       (pages.post('p1').replace('&quot;name&quot;: &quot;example&quot;', '&quot;x&quot;: 1'), 'posts'),
                       (pages.comment('c1').replace('&quot;name&quot;: &quot;example&quot;', '&quot;x&quot;: 1'),
                        'comments')):
        with pytest.raises(SnsError) as caught:
            web.search_results(pages.page(unit), kind)
        assert caught.value.reason == 'shape_changed', kind
