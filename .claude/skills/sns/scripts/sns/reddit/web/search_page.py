"""System: Reddit's search page — www.reddit.com/search/, a community's /r/<name>/search/, and the next results the
page loads itself from /svc/shreddit/[r/<name>/]search/ — an HTML document Reddit owns. Its results leave here as the
skill's records (built by records.py from the fields the page shows), with where the next results are.

A result is a unit the page marks for its own telemetry (view-events="search/view/<kind>") with a JSON context naming
its ids; the rest is read from the unit's markup: the permalink, the time (faceplate-timeago ts), the numbers
(faceplate-number), the text. The page shows less than the .json listing did: what it does not show is null (post <url>,
about and profile read the rest), and a post's text is Reddit's excerpt (excerpt, never text). A page with none of these
units and no "no results" message is a page this module no longer reads (shape_changed), never an empty result.
"""
import html
import json
import re
from datetime import datetime
from urllib.parse import parse_qsl, urlsplit

from sns.errors import SnsError

from sns.reddit.web.records import community, comment, post, user

VIEWS = {'posts': 'post', 'comments': 'comment', 'subs': 'subreddit', 'users': 'people'}
_UNIT = re.compile(r'<search-telemetry-tracker\b(?=[^>]*\sview-events="search/view/([a-z_]+)")[^>]*>')
_TRACKER = re.compile(r'<(/?)search-telemetry-tracker\b[^>]*>')
_CONTEXT = re.compile(r'data-faceplate-tracking-context="([^"]*)"')
_NEXT = re.compile(r'<faceplate-partial\b[^>]*\ssrc="(/svc/shreddit/(?:r/[A-Za-z0-9_]+/)?search/\?[^"]*)"')
_EMPTY = re.compile(r'<[a-z][a-z0-9-]*\b[^>]*\sdata-testid=["\']search-error-message["\']')
_COUNTER = re.compile(r'data-testid=["\']search-counter-row["\']')  # a comment's post's numbers start here
_NUMBER = r'<faceplate-number\b[^>]*\bnumber="(-?\d+)"[^>]*>\s*</faceplate-number>\s*'
# What the page does not show of each record: null, not the default a .json record would give it.
_UNSHOWN = {
    'post': ('text', 'upvote_ratio', 'post_type', 'link_url', 'domain', 'flair', 'locked', 'archived', 'pinned',
             'distinguished', 'edited_at', 'removed', 'contest_mode', 'suggested_sort', 'num_crossposts',
             'num_duplicates', 'media', 'poll', 'crosspost'),
    'comment': ('parent_id', 'score_hidden', 'depth', 'is_op', 'distinguished', 'author_flair', 'pinned', 'locked',
                'edited_at', 'collapsed', 'collapsed_reason', 'controversial', 'removed', 'media'),
    'subreddit': ('title', 'description', 'subscribers', 'active', 'created_at', 'visibility'),
    'user': ('post_karma', 'comment_karma', 'created_at', 'moderator', 'admin', 'verified'),
}


def _changed(what):
    return SnsError('failed', f'Reddit\'s search page has changed: {what}.',
                    'Retry once; if it persists, report it so the skill can be updated.', reason='shape_changed')


def _context(tag):
    found = _CONTEXT.search(tag)
    try:
        value = json.loads(html.unescape(found[1])) if found else None
    except ValueError:
        value = None
    if not isinstance(value, dict):
        raise _changed('a result without the context that names it')
    return value


def _end(document, start):
    """Where the tracker opened just before `start` closes (trackers nest inside a unit)."""
    depth = 1
    for tag in _TRACKER.finditer(document, start):
        depth += -1 if tag[1] else 1
        if depth == 0:
            return tag.start()
    raise _changed('a result that never ends')


def _units(document, view):
    """(context, markup) of each result of one kind, in the page's order; a unit's markup is what its tracker holds."""
    return [(_context(mark[0]), document[mark.end():_end(document, mark.end())])
            for mark in _UNIT.finditer(document) if mark[1] == view]


def _first(pattern, markup, convert=None):
    found = re.search(pattern, markup, re.S)
    if not found:
        return None
    return convert(found[1]) if convert else html.unescape(found[1])


def _epoch(value):
    try:
        return datetime.fromisoformat(value).timestamp()
    except (TypeError, ValueError):
        return None


def _plain(markup):
    """A rendered body → text: paragraphs apart, a link as [label](address), entities decoded."""
    markup = re.sub(r'<a\b[^>]*\bhref="([^"]*)"[^>]*>(.*?)</a>',
                    lambda m: f'[{re.sub(r"<[^>]+>", "", m[2]).strip()}]({html.unescape(m[1])})', markup, flags=re.S)
    markup = re.sub(r'<br\s*/?>', '\n', markup)
    markup = re.sub(r'</(p|li|blockquote|h\d)>', '\n\n', markup)
    lines = (' '.join(line.split()) for line in html.unescape(re.sub(r'<[^>]+>', '', markup)).split('\n'))
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip()


def _blank(record, kind):
    return {**record, **{key: None for key in _UNSHOWN[kind]}}


def _flag(value):
    return value if isinstance(value, bool) else None


def _ids(context, *path):
    value = context
    for key in path:
        value = value.get(key) if isinstance(value, dict) else None
    return value if isinstance(value, str) else None


def _post(context, markup):
    identity = _ids(context, 'post', 'id')
    permalink = _first(r'data-testid="post-title"[^>]*\bhref="([^"]+)"', markup) or \
        _first(r'<a\b[^>]*\bhref="([^"]+)"[^>]*\bdata-testid="post-title"', markup)
    if not identity or not identity.startswith('t3_') or not permalink or not _ids(context, 'post', 'title') \
            or not _ids(context, 'subreddit', 'name'):
        raise _changed('a post without its id, address, title or community')
    data = {'name': identity, 'title': _ids(context, 'post', 'title'), 'permalink': permalink,
            'subreddit': _ids(context, 'subreddit', 'name'), 'author': _ids(context, 'profile', 'name'),
            'author_fullname': _ids(context, 'profile', 'id'),
            'created_utc': _epoch(_first(r'<faceplate-timeago\b[^>]*\bts="([^"]+)"', markup)),
            'score': _first(_NUMBER + r'votes?\b', markup, int),
            'num_comments': _first(_NUMBER + r'comments?\b', markup, int),
            'over_18': (context.get('post') or {}).get('nsfw'), 'spoiler': (context.get('post') or {}).get('spoiler')}
    excerpt = _ids(context, 'search', 'snippet')
    return {**_blank(post(data), 'post'), 'excerpt': html.unescape(excerpt) if excerpt else None,
            'nsfw': _flag((context.get('post') or {}).get('nsfw')),
            'spoiler': _flag((context.get('post') or {}).get('spoiler')),
            **({} if data['author'] else {'author': None})}


def _comment(context, markup):
    identity, post_id = _ids(context, 'comment', 'id'), _ids(context, 'comment', 'post_id')
    permalink = _first(r'<a\b[^>]*\bhref="(/r/[^"]+/comments/[^"]+/' + re.escape((identity or 'x')[3:]) + r'/)"', markup)
    body = re.search(r'<div\b[^>]*\bid="search-comment-' + re.escape(identity or 'x') + r'-post-rtjson-content"[^>]*>'
                     r'(.*?)</div>\s*</span>', markup, re.S)
    if not identity or not identity.startswith('t1_') or not post_id or not permalink or not body \
            or not _ids(context, 'subreddit', 'name'):
        raise _changed('a comment without its id, address, text or community')
    times = re.findall(r'<faceplate-timeago\b[^>]*\bts="([^"]+)"', markup)  # the post's, then the comment's
    after_body = markup[body.end():]
    data = {'name': identity, 'link_id': post_id, 'permalink': permalink, 'body': _plain(body[1]),
            'author': _first(r'/svc/shreddit/user-hover-card/([A-Za-z0-9_-]+)\?commentId=', markup),
            'subreddit': _ids(context, 'subreddit', 'name'),
            'created_utc': _epoch(times[1] if len(times) > 1 else None),
            'score': _first(_NUMBER + r'votes?\b', _COUNTER.split(after_body)[0], int)}
    return {**_blank(comment(data), 'comment'), 'post_title': _ids(context, 'post', 'title'),
            **({} if data['author'] else {'author': None})}


def _community(context, markup):
    identity, name = _ids(context, 'subreddit', 'id'), _ids(context, 'subreddit', 'name')
    if not identity or not identity.startswith('t5_') or not name:
        raise _changed('a community without its id or name')
    data = {'name': identity, 'display_name': name, 'over18': (context.get('subreddit') or {}).get('nsfw'),
            'public_description': _first(r'data-testid="search-subreddit-desc-text"[^>]*>(.*?)</p>', markup, _plain)}
    return {**_blank(community(data), 'subreddit'), 'text': data['public_description'],
            'nsfw': _flag((context.get('subreddit') or {}).get('nsfw')),
            'weekly_visitors': _first(_NUMBER + r'weekly visitors?\b', markup, int)}


def _user(context, markup):
    identity, name = _ids(context, 'profile', 'id'), _ids(context, 'profile', 'name')
    if not identity or not identity.startswith('t2_') or not name:
        raise _changed('an account without its id or name')
    data = {'id': identity[3:], 'name': name,
            'subreddit': {'public_description': _first(r'data-testid="search-subreddit-desc-text"[^>]*>(.*?)</p>',
                                                       markup, _plain)}}
    return {**_blank(user(data), 'user'), 'text': data['subreddit']['public_description'],
            'karma': _first(_NUMBER + r'karma\b', markup, int)}


_READERS = {'post': _post, 'comment': _comment, 'subreddit': _community, 'people': _user}


def results(document, kind):
    """(records, next) of one search page for `kind` (posts, comments, subs, users): next is where the following
    results are — the page's own address for them, path?query — or None. Raises empty when the page says it found
    nothing, and shape_changed when it shows neither results nor that message."""
    view = VIEWS[kind]
    document = re.sub(r'<!--.*?-->', '', document, flags=re.S)  # what a comment says is not the page
    units = [unit for unit in _units(document, view)
             if view != 'post' or (unit[0].get('action_info') or {}).get('type') in (None, 'post')]
    if not units:
        if _EMPTY.search(document):
            raise SnsError('empty', 'Reddit\'s search found nothing for these words.',
                           'Try other words, another --type or a wider --time.')
        raise _changed('no results and no "no results" message')
    records, seen = [], set()
    for context, markup in units:
        record = _READERS[view](context, markup)
        if record['id'] not in seen:
            seen.add(record['id'])
            records.append(record)
    following = _first(_NEXT.pattern, document)
    if following:
        next_request(following)  # an address that cannot be sent as named is the page's change, not a later loop
    return records, following


def next_request(address):
    """(path, query) of a next-results address a page named, for routes to check before it is sent."""
    parts = urlsplit(address if isinstance(address, str) else '')
    if parts.scheme or parts.netloc or not parts.path:
        raise _changed('a next-results address off the site')
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    if len({key for key, _ in pairs}) != len(pairs):
        raise _changed('a next-results address that names a value twice')
    return parts.path, dict(pairs)

