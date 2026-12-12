"""search, related and me through the real cli."""
import json

import pytest

from tests.sns.reddit import search_pages as pages
from tests.sns.reddit.scene import VIEWER
from tests.sns.reddit.shapes import listing, post
from tests.sns.support.cli import command_of, more_line


def page(reddit, document, path='/search/', **query):
    """The search page Reddit serves for these query values (the words, type and sort at least)."""
    return reddit.respond({'body': document}, path=path, query=query)


def test_search_sends_the_words_as_they_are(reddit):
    reddit.me()
    page(reddit, pages.page(pages.post('a')), q='"claude code" author:someone', type='posts', sort='relevance')
    code, out, _ = reddit.run('reddit', 'search', '"claude code" author:someone')
    assert code == 0 and out.startswith('reddit search · sort=relevance · type=posts · 1 shown'), out
    assert reddit.paths() == ['/api/me.json', '/search/'] and reddit.fetches()[1]['html'] is True


def test_search_inside_one_community(reddit):
    reddit.me()
    page(reddit, pages.page(pages.post('a')), path='/r/example/search/', q='sync', sort='new')
    code, out, _ = reddit.run('reddit', 'search', 'sync', '--in', 'r/example', '--sort', 'new')
    assert code == 0 and 'within=r/example' in out.splitlines()[0]


def test_search_communities_and_users(reddit):
    reddit.me()
    page(reddit, pages.page(pages.community('s1', 'ObsidianMD', visitors=200000)), type='communities')
    code, out, _ = reddit.run('reddit', 'search', 'obsidian', '--type', 'subs')
    assert code == 0 and '[s1] r/ObsidianMD · 200000 weekly visitors' in out, out
    reddit.me()
    page(reddit, pages.page(pages.person('u1', 'someone', karma=5)), type='people')
    code, out, _ = reddit.run('reddit', 'search', 'someone', '--type', 'users')
    assert code == 0 and '[u1] u/someone · karma=5' in out, out


def test_search_comments_names_the_post_each_sits_under(reddit):
    """R13: --type comments reads the comments Reddit's search page finds, each with its post."""
    reddit.me()
    page(reddit, pages.page(pages.comment('c1', post_title='Weekly limits thread', votes=7)), type='comments')
    code, out, _ = reddit.run('reddit', 'search', 'limits', '--type', 'comments')
    assert code == 0 and '[c1] u/replier' in out and 'score=7' in out, out
    assert 'on: r/example · "Weekly limits thread"' in out and 'See the doc (https://example.com/doc)' in out


def test_a_post_shows_the_pages_excerpt_and_the_text_stays_unread(reddit):
    for _ in range(2):
        reddit.me()
        page(reddit, pages.page(pages.post('a', snippet='The cap went down this week')))
    code, out, _ = reddit.run('reddit', 'search', 'cap', '--json')
    [record] = json.loads(out)['results']
    assert code == 0 and record['excerpt'] == 'The cap went down this week' and record['text'] is None
    code, out, _ = reddit.run('reddit', 'search', 'cap')  # the same page again, as text
    assert 'excerpt[27 of 27 chars shown]: "The cap went down this week"' in out, out


def test_more_reads_the_next_results_where_the_page_said_they_are(reddit):
    following = '/svc/shreddit/search/?q=cap&type=posts&sort=relevance&cursor=CUR1'
    reddit.me()
    page(reddit, pages.page(pages.post('a'), pages.post('b'), following=following), q='cap')
    code, out, _ = reddit.run('reddit', 'search', 'cap', '--json')
    first = json.loads(out)
    assert code == 0 and [r['id'] for r in first['results']] == ['t3_a', 't3_b'] and first['request_count'] == 2
    reddit.me()
    page(reddit, pages.page(pages.post('c')), path='/svc/shreddit/search/', cursor='CUR1', q='cap')
    code, out, _ = reddit.run(*command_of('more: ' + first['next']))
    second = json.loads(out)
    assert code == 0 and [r['id'] for r in second['results']] == ['t3_c'], second
    assert reddit.paths()[-1] == '/svc/shreddit/search/' and reddit.fetches()[-1]['html'] is True


def test_limit_reads_pages_until_it_has_enough(reddit):
    following = '/svc/shreddit/search/?q=cap&type=posts&sort=relevance&cursor=CUR1'
    reddit.me()
    page(reddit, pages.page(pages.post('a'), pages.post('b'), following=following), q='cap')
    page(reddit, pages.page(pages.post('c'), pages.post('d')), path='/svc/shreddit/search/', cursor='CUR1')
    code, out, _ = reddit.run('reddit', 'search', 'cap', '--limit', '3', '--json')
    envelope = json.loads(out)
    assert code == 0 and [r['id'] for r in envelope['results']] == ['t3_a', 't3_b', 't3_c']
    assert envelope['request_count'] == 3, 'the account check and one request per page'


def test_a_page_that_changed_is_a_failure_not_an_empty_search(reddit):
    reddit.me()
    page(reddit, pages.page(side=pages.community('s9', 'elsewhere')))
    code, out, _ = reddit.run('reddit', 'search', 'cap')
    assert code == 6 and json.loads(out)['message'].startswith("Reddit's search page has changed"), out


def test_a_handle_of_the_json_search_is_refused_before_any_request(reddit):
    """A more: handle saved by the .json search continues from a fullname, not a page's address: exit 2, and no
    search request is sent."""
    from sns import handles
    from sns.reading import context
    from sns.reddit import PLATFORM
    old = context(PLATFORM, 'search', 'cap', {'sort': 'relevance', 'time': None, 'type': 'posts', 'within': None,
                                              'nsfw': None}, 'u0')
    number = handles.save(old, {'cursor': 't3_old'}, viewer='example_viewer', deadline=None)
    reddit.me()
    code, out, _ = reddit.run('reddit', 'search', 'cap', '--after', str(number))
    assert code == 2 and 'cannot be followed' in json.loads(out)['message'], out
    assert '/search/' not in reddit.paths() and not any(p.startswith('/svc/') for p in reddit.paths())


def test_search_refusals(reddit):
    for args in (['x', '--type', 'subs', '--in', 'r/example'], ['x', '--in', 'r/a+b'], ['   '],
                 ['x', '--type', 'users', '--since', '2026-01-01', '--sort', 'new'],
                 ['x', '--type', 'users', '--since', '2026-01-01'], ['x', '--type', 'comments', '--in', 'r/example'],
                 ['x', '--type', 'subs', '--time', 'week']):
        code, out, _ = reddit.run('reddit', 'search', *args)
        assert code == 2, args
    assert reddit.fetches() == []


def test_an_empty_search_is_not_retried(reddit):
    reddit.me()
    page(reddit, pages.page(empty=True))
    code, out, _ = reddit.run('reddit', 'search', '"zqxv plorbnik"')
    assert code == 7 and reddit.paths() == ['/api/me.json', '/search/']


def test_an_empty_search_in_a_window_is_empty(reddit):
    # measured 2026-10-20: an empty answer under --since came back as 8
    reddit.me()
    page(reddit, pages.page(empty=True), path='/r/example/search/')
    code, out, _ = reddit.run('reddit', 'search', 'x', '--in', 'r/example', '--sort', 'new', '--since', '2026-10-13',
                              '--json')
    envelope = json.loads(out)
    assert code == 7 and envelope['error'] == 'empty' and envelope['stop_reason'] == 'exhausted'


def test_related_reads_the_other_discussions_of_a_link(reddit):
    reddit.me().json('/duplicates/aaa1.json', [listing([post('aaa1')]), listing([post('bbb2', subreddit='other')])])
    code, out, _ = reddit.run('reddit', 'related', 'https://www.reddit.com/r/example/comments/aaa1/t/')
    assert code == 0 and '[p1] r/other' in out


def test_related_with_no_other_discussion_is_empty(reddit):
    reddit.me().json('/duplicates/aaa1.json', [listing([post('aaa1')]), listing([])])
    code, out, _ = reddit.run('reddit', 'related', 'aaa1')
    assert code == 7


def test_related_takes_a_post_or_a_comment_link_and_nothing_else(reddit):
    code, out, _ = reddit.run('reddit', 'related', 'r/example')
    assert code == 2 and reddit.fetches() == []
    reddit.me().json('/duplicates/aaa1.json', [listing([post('aaa1')]), listing([post('bbb2', subreddit='other')])])
    code, out, _ = reddit.run('reddit', 'related', 'https://www.reddit.com/r/example/comments/aaa1/t/ccc3/')
    assert code == 0 and '[p1] r/other' in out


def test_me_saved_reads_under_the_logged_in_name(reddit):
    reddit.me().json(f'/user/{VIEWER}/saved.json', listing([post('a')]))
    code, out, _ = reddit.run('reddit', 'me', 'saved')
    assert code == 0 and reddit.paths() == ['/api/me.json', f'/user/{VIEWER}/saved.json']


def test_me_subs_logged_out(reddit):
    reddit.me().json('/subreddits/mine/subscriber.json', listing([], modhash=''))
    code, out, _ = reddit.run('reddit', 'me', 'subs')
    assert code == 4


def test_me_shows_what_it_held_back_without_a_listing_request(reddit):
    # Codex P7: the held-back tail of a me read sent a listing request; it costs only the account check now
    reddit.me().json('/subreddits/mine/subscriber.json',
                     listing([{'kind': 't5', 'data': {'id': f's{n}', 'name': f't5_s{n}', 'display_name': f'sub{n}'}}
                              for n in (1, 2)]))
    code, out, _ = reddit.run('reddit', 'me', 'subs', '--limit', '1')
    more = more_line(out)
    before = len(reddit.fetches())
    reddit.me()
    code, out, _ = reddit.run(*command_of(more))
    assert code == 0 and 'sub2' in out and len(reddit.fetches()) == before + 1
    assert reddit.paths()[-1] == '/api/me.json'


def message(kind_of_reply, n=1, new=True):
    """A synthetic inbox item as Reddit's /message listings send it (a t1 shaped as a message)."""
    return {'kind': 't1', 'data': {
        'id': f'm{n}', 'name': f't1_m{n}', 'author': f'replier{n}', 'body': f'reply text {n}',
        'context': f'/r/example/comments/aaa1/title/m{n}/?context=3', 'created_utc': 1792000000 + n,
        'link_title': 'A post title', 'subreddit': 'example', 'parent_id': 't1_parent', 'new': new,
        'type': kind_of_reply, 'was_comment': True, 'subject': 'comment reply'}}


@pytest.mark.parametrize('collection,path,kind_of_reply', [
    ('comment-replies', '/message/comments.json', 'comment_reply'),
    ('post-replies', '/message/selfreply.json', 'post_reply'),
    ('mentions', '/message/mentions.json', 'username_mention')])
def test_me_reads_what_others_sent_you_without_marking_it_read(reddit, collection, path, kind_of_reply):
    reddit.me().json(path, listing([message(kind_of_reply)]), query={'mark': 'false'})
    code, out, _ = reddit.run('reddit', 'me', collection, '--json')
    envelope = json.loads(out)
    record = envelope['results'][0]
    assert code == 0 and reddit.paths() == ['/api/me.json', path]
    assert record['kind'] == 'reply' and record['type'] == kind_of_reply and record['unread'] is True
    assert record['author'] == {'name': 'replier1', 'id': None, 'url': 'https://www.reddit.com/user/replier1/'} and record['post_title'] == 'A post title'
    assert record['url'] == 'https://www.reddit.com/r/example/comments/aaa1/title/m1/?context=3'
    assert record['created_at'] and record['id'] == 't1_m1'


def test_me_inbox_text_names_who_replied_where(reddit):
    reddit.me().json('/message/comments.json', listing([message('comment_reply', new=False)]))
    code, out, _ = reddit.run('reddit', 'me', 'comment-replies')
    assert code == 0 and 'u/replier1' in out and 'r/example' in out and 'A post title' in out


@pytest.mark.parametrize('collection', ['downvoted', 'hidden'])
def test_me_collections_read_posts_and_comments_across_pages(reddit, collection):
    path = f'/user/{VIEWER}/{collection}.json'
    reddit.me().json(path, listing([post('a')], after='t3_a'), query={'limit': 100})
    reddit.me().json(path, listing([{'kind': 't1', 'data': {'id': 'c1', 'name': 't1_c1', 'body': 'synthetic comment', 'author': 'example_user', 'parent_id': 't3_a', 'link_id': 't3_a'}}]), query={'limit': 100, 'after': 't3_a'})
    code, out, _ = reddit.run('reddit', 'me', collection, '--limit', '1', '--json')
    first = json.loads(out)
    assert code == 0 and first['results'][0]['id'] == 't3_a' and first['results'][0]['kind'] == 'post'
    assert first['request_count'] == 2
    code, out, _ = reddit.run(*command_of('more: ' + first['next']))
    second = json.loads(out)
    assert code == 0 and second['results'][0]['id'] == 't1_c1' and second['results'][0]['kind'] == 'comment'
    assert second['request_count'] == 2 and reddit.paths() == ['/api/me.json', path, '/api/me.json', path]


def test_a_rate_limit_on_the_search_page_stops_its_bucket_only(reddit):
    """The search page has a window of its own (600, Reddit's headers): a 429 there holds that bucket; a listing goes on."""
    reddit.me().respond({'status': 429, 'body': '', 'ratelimit': {'used': '600', 'remaining': '0', 'reset': '200'}},
                        path='/search/')
    code, out, _ = reddit.run('reddit', 'search', 'cap')
    assert code == 10 and json.loads(out)['limit']['scope'] == 'search_page', out
    reddit.me()
    code, out, _ = reddit.run('reddit', 'search', 'cap')
    assert code == 10 and reddit.paths().count('/search/') == 1, 'the search page is not asked again before its reset'
    reddit.me().json('/r/example/top.json', listing([post('a')]))
    code, out, _ = reddit.run('reddit', 'sub', 'r/example', '--sort', 'top')
    assert code == 0


def test_a_challenge_on_the_search_page_blocks_every_reddit_read(reddit):
    reddit.me().respond({'status': 403, 'body': '<html><script src="/js_challenge.js"></script></html>'},
                        path='/search/')
    code, out, _ = reddit.run('reddit', 'search', 'cap')
    assert code == 5 and json.loads(out)['error'] == 'blocked'
    sent = len(reddit.fetches())
    code, out, _ = reddit.run('reddit', 'feed')
    assert code == 5 and len(reddit.fetches()) == sent


def test_the_command_s_type_reads_every_page_whatever_the_next_address_says(reddit):
    """The next address may leave type out: the page is still read as --type posts (review of S3b: KeyError)."""
    following = '/svc/shreddit/search/?q=cap&cursor=CUR1'
    reddit.me()
    page(reddit, pages.page(pages.post('a'), following=following), q='cap')
    code, out, _ = reddit.run('reddit', 'search', 'cap', '--json')
    first = json.loads(out)
    reddit.me()
    page(reddit, pages.page(pages.post('b')), path='/svc/shreddit/search/', cursor='CUR1')
    code, out, _ = reddit.run(*command_of('more: ' + first['next']))
    assert code == 0 and [r['id'] for r in json.loads(out)['results']] == ['t3_b'], out


def test_a_continuation_that_cannot_be_followed_says_to_search_again(reddit):
    """A handle naming a page that is not a search page is refused before it is sent, saying to search again — not a
    redirect; an --out file holding the .json search's cursor is refused with no offer to rerun it (review)."""
    from sns import handles
    from sns.reading import context
    from sns.reddit import PLATFORM
    identity = {'sort': 'relevance', 'time': None, 'type': 'posts', 'within': None, 'nsfw': None}
    number = handles.save(context(PLATFORM, 'search', 'cap', identity, 'u0'),
                          {'cursor': '/svc/shreddit/hamburger-menu/'}, viewer='example_viewer', deadline=None)
    reddit.me()
    code, out, _ = reddit.run('reddit', 'search', 'cap', '--after', str(number))
    envelope = json.loads(out)
    assert code == 2 and 'redirect' not in envelope['message'] and 'search again' in envelope['fix'].lower(), envelope
    assert not any(p.startswith('/svc/') for p in reddit.paths())


def test_an_out_file_of_the_json_search_is_refused_without_offering_the_same_command(reddit, tmp_path):
    """An --out collection saved by the .json search resumes from a fullname: exit 2, and no next command that would
    only meet the same refusal (review of S3b)."""
    from sns.reading import context
    from sns.reddit import PLATFORM
    identity = {'sort': 'relevance', 'time': None, 'type': 'posts', 'within': None, 'nsfw': None}
    path = tmp_path / 'search.ndjson'
    lines = [{'kind': 'header', 'format': 1, 'platform': 'reddit', 'viewer': VIEWER, 'started_at': '2026-12-01T00:00:00',
              'context': context(PLATFORM, 'search', 'cap', identity, 'u0')},
             {'kind': 'post', 'id': 't3_a'},
             {'kind': 'page', 'state': {'cursor': 't3_old'}, 'ids': ['t3_a'], 'n': 1, 'stop_reason': 'limit_reached',
              'end': 'interrupted'}]
    path.write_text(''.join(json.dumps(line) + '\n' for line in lines))
    reddit.me()
    code, out, _ = reddit.run('reddit', 'search', 'cap', '--out', str(path), '--json')
    envelope = json.loads(out)
    assert code == 2 and 'cannot be followed' in envelope['message'] and not envelope.get('next'), envelope
    assert not any(p.startswith(('/svc/', '/search/')) for p in reddit.paths())


def test_a_network_block_after_records_offers_no_command_that_would_meet_it_again(reddit, tmp_path):
    """The network-security 403 says the same request gets the same answer, so after records it keeps them and offers
    no more: or --out rerun that would send it again (final review)."""
    following = '/svc/shreddit/search/?q=cap&type=posts&sort=relevance&cursor=CUR1'
    blocked = {'status': 403, 'body': '<html><p>blocked by network security.</p></html>',
               'ratelimit': {'used': None, 'remaining': None, 'reset': None}}
    for out in (None, tmp_path / 'cap.ndjson'):
        reddit.me()
        page(reddit, pages.page(pages.post('a'), following=following), q='cap')
        reddit.respond(blocked, path='/svc/shreddit/search/')
        code, text, _ = reddit.run('reddit', 'search', 'cap', '--limit', '2', '--json',
                                   *(['--out', str(out)] if out else []))
        envelope = json.loads(text)
        assert code == 8 and not envelope.get('next'), envelope
        assert envelope.get('count') == 1 if out else [r['id'] for r in envelope['results']] == ['t3_a']
