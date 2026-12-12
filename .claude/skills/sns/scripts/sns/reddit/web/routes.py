"""What may be requested, in which of Reddit's buckets it counts, and how each read surface becomes a request.

Only read endpoints the commands use are allowed: a path is checked here before it is sent and again when a redirect
leads elsewhere. Wiki pages count in their own bucket; every other .json read in the general one. A share link is
requested as a page: Reddit sends no rate-limit headers for it and does not count it in a .json bucket, so it has a
named bucket of its own that is never measured (only a 429 can stop it).
"""
import re
from dataclasses import dataclass, field

from sns.errors import SnsError

FEED_SORTS = ('best', 'hot', 'new', 'top', 'rising', 'controversial')
SUB_SORTS = ('hot', 'new', 'top', 'rising', 'controversial')
COMMENT_SORTS = ('best', 'top', 'new', 'controversial', 'old', 'qa')
PROFILE_TYPES = ('overview', 'posts', 'comments')
PROFILE_SORTS = ('new', 'hot', 'top', 'controversial')
SEARCH_TYPES = ('posts', 'comments', 'subs', 'users')
SEARCH_SORTS = ('relevance', 'hot', 'top', 'new', 'comments')
TIMES = ('hour', 'day', 'week', 'month', 'year', 'all')
ME_COLLECTIONS = ('subs', 'saved', 'upvoted', 'downvoted', 'hidden', 'comment-replies', 'post-replies', 'mentions')
# What others sent the account, read with mark=false so reading never marks it read (measured 2026-10-21: the unread
# count and each item's `new` stayed); /message/inbox is not used because it carries private messages too.
_INBOX = {'comment-replies': 'comments', 'post-replies': 'selfreply', 'mentions': 'mentions'}
PAGE_SIZE = 100          # what a listing page asks for; what is not shown waits in the handle
THREAD_LIMIT = 500       # comments a post read asks for
THREAD_DEPTH = 10
BATCH = 100              # ids one morechildren request may carry
GENERAL, WIKI, SHARE, SEARCH_PAGE = 'general', 'wiki', 'share', 'search_page'

_SUB = r'[A-Za-z0-9_]+'
_ID = r'[A-Za-z0-9]+'
_ROUTES = (
    (r'/(best|hot|new|top|rising|controversial)\.json', GENERAL),
    (rf'/r/{_SUB}(\+{_SUB})*/(hot|new|top|rising|controversial)\.json', GENERAL),
    (rf'/r/{_SUB}/about(/rules|/moderators)?\.json', GENERAL),
    (rf'/user/[A-Za-z0-9_-]+/m/{_SUB}/(hot|new|top|rising|controversial)\.json', GENERAL),
    (rf'/r/{_SUB}/wiki/[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)?\.json', WIKI),
    (rf'/(r/{_SUB}/)?comments/{_ID}(/[^/]+/{_ID})?\.json', GENERAL),
    (rf'/duplicates/{_ID}\.json', GENERAL),
    (r'/user/[A-Za-z0-9_-]+/(about|overview|submitted|comments|saved|upvoted|downvoted|hidden)\.json', GENERAL),
    (r'/(subreddits/search|subreddits/mine/subscriber|api/me|api/morechildren)\.json', GENERAL),
    (r'/message/(comments|selfreply|mentions)\.json', GENERAL),
)
# The pages read as HTML: the site's search and one community's (B6: search.json answers 403 from some networks).
_PAGES = (
    (r'/search/', SEARCH_PAGE),
    (rf'/r/{_SUB}/search/', SEARCH_PAGE),
    (r'/svc/shreddit/search/', SEARCH_PAGE),          # the next results: a part the page loads itself
    (rf'/svc/shreddit/r/{_SUB}/search/', SEARCH_PAGE),
)


@dataclass(frozen=True)
class Request:
    path: str | None
    query: dict = field(default_factory=dict)
    expect: str = 'listing'      # the response shape (see classify)
    personal: bool = False       # the user's own surface: an empty modhash there means logged out
    url: str | None = None       # a share link, requested as a page
    inbox: bool = False          # a /message listing: its t1 children are replies sent to the account
    html: bool = False           # the page a person sees (search), not a .json endpoint
    results: str | None = None   # a search page: the --type its results are read as (the page's own type= aside)

    @property
    def bucket(self):
        return SHARE if self.url else bucket_of(self.path, html=self.html)

    @property
    def measured(self):
        """Whether Reddit reports a window for this bucket (a share link's answer carries no headers)."""
        return self.url is None


def bucket_of(path, redirected=False, html=False):
    """The bucket of an allowed path (html: of an allowed page); anything else is refused (an argument error for a path
    this skill built, a failed read when Reddit's redirect led there)."""
    refusal = SnsError('failed', 'Reddit redirected to an endpoint this skill does not read.',
                       'Open the link in the Aside browser and pass its permalink.') if redirected else \
        SnsError('argument', 'Not a Reddit endpoint this skill reads.', 'Report this as a skill bug.')
    shape = r'/(?!/)[A-Za-z0-9_+./-]+/' if html else r'/(?!/)[A-Za-z0-9_+./-]+\.json'
    if (not isinstance(path, str) or not re.fullmatch(shape, path)
            or any(part in ('.', '..') for part in path.split('/'))):
        raise refusal
    for pattern, bucket in _PAGES if html else _ROUTES:
        if re.fullmatch(pattern, path):
            return bucket
    raise refusal


def _query(**values):
    return {key: value for key, value in values.items() if value is not None}


def feed(sort, time=None, after=None):
    return Request(f'/{sort}.json', _query(limit=PAGE_SIZE, t=time, after=after), personal=True)


def listing(sub, sort, time=None, after=None):
    return Request(f'/r/{sub}/{sort}.json', _query(limit=PAGE_SIZE, t=time, after=after))


def custom_feed(owner, feed, sort, time=None, after=None):
    """A custom feed's posts: a listing under its owner's account, sorted like a community's."""
    return Request(f'/user/{owner}/m/{feed}/{sort}.json', _query(limit=PAGE_SIZE, t=time, after=after))


def post_alone(post_id):
    """The post with as little of its thread as Reddit sends (for its pictures)."""
    return Request(f'/comments/{post_id}.json', _query(limit=1, depth=1), expect='post_pair')


def _comment_sort(sort):
    return 'confidence' if sort == 'best' else sort


def post(post_id, sort, comment_id=None, context=None):
    suffix = f'/_/{comment_id}' if comment_id else ''
    return Request(f'/comments/{post_id}{suffix}.json',
                   _query(limit=THREAD_LIMIT, depth=THREAD_DEPTH, sort=_comment_sort(sort), context=context),
                   expect='post_pair')


def subtree(post_id, comment_id, sort):
    """One comment and what hangs under it ('continue this thread')."""
    return post(post_id, sort, comment_id, context=0)


def morechildren(post_id, ids, sort):
    if not 1 <= len(ids) <= BATCH or any(not re.fullmatch(_ID, i) for i in ids):
        raise SnsError('argument', 'A comment expansion takes 1 to 100 comment ids.', 'Report this as a skill bug.')
    return Request('/api/morechildren.json', {'api_type': 'json', 'link_id': f't3_{post_id}', 'children': ','.join(ids),
                                              'sort': _comment_sort(sort)}, expect='morechildren')


def profile(user, kind, sort, time=None, after=None):
    path = {'overview': 'overview', 'posts': 'submitted', 'comments': 'comments'}[kind]
    return Request(f'/user/{user}/{path}.json', _query(limit=PAGE_SIZE, sort=sort, t=time, after=after))


def search_page(text, kind, sort, time=None, sub=None, nsfw=False):
    """The site's search page (or a community's) as HTML: what a person sees for these words; its next results come
    from the address it names (search_next)."""
    values = _query(q=text, type={'posts': 'posts', 'comments': 'comments', 'subs': 'communities',
                                  'users': 'people'}[kind], sort=sort, t=time)
    if nsfw:
        values['include_over_18'] = 'on'
    return Request(f'/r/{sub}/search/' if sub else '/search/', values, expect='search_page', html=True, results=kind)


def search_next(path, query, kind):
    """The next results a search page named (its own address for them), read as `kind`; an address that is not a
    search page (a handle the model passed back) is refused before it is sent."""
    try:
        bucket_of(path, html=True)
    except SnsError:
        raise SnsError('argument', 'This continuation does not name a Reddit search page, so it cannot be followed.',
                       'Search again: run the same reddit search without --after (with --out, a new path).') from None
    return Request(path, query, expect='search_page', html=True, results=kind)


def related(post_id, after=None):
    return Request(f'/duplicates/{post_id}.json', _query(limit=PAGE_SIZE, after=after), expect='duplicates')


def mine(collection, name, after=None):
    """The user's own lists; saved, upvoted, downvoted and hidden are read under the logged-in name the account check returned."""
    if collection in _INBOX:
        return Request(f'/message/{_INBOX[collection]}.json', _query(limit=PAGE_SIZE, after=after, mark='false'),
                       personal=True, inbox=True)
    path = '/subreddits/mine/subscriber.json' if collection == 'subs' else f'/user/{name}/{collection}.json'
    return Request(path, _query(limit=PAGE_SIZE, after=after), personal=True)


def community(sub):
    return Request(f'/r/{sub}/about.json', expect='thing:t5')


def rules(sub):
    return Request(f'/r/{sub}/about/rules.json', expect='rules')


def moderators(sub):
    return Request(f'/r/{sub}/about/moderators.json', expect='moderators')


def pinned(sub):
    """The first page of hot: Reddit puts a community's pinned posts at its top (P2 R5: one request with the whole
    records, where about/sticky.json costs a redirect and a request per slot)."""
    return Request(f'/r/{sub}/hot.json', {'limit': 10})


def wiki_page(sub, page):
    return Request(f'/r/{sub}/wiki/{page}.json', expect='wiki_page')


def wiki_index(sub):
    return Request(f'/r/{sub}/wiki/pages.json', expect='wiki_index')


def user(name):
    return Request(f'/user/{name}/about.json', expect='thing:t2')


def me():
    return Request('/api/me.json', expect='me')


def share(url):
    return Request(None, url=url, expect='page')
