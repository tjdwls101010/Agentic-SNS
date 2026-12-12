"""search: posts, comments, communities or users, across Reddit or posts inside one community, read from Reddit's own
search page (its .json search answers 403 from some networks). The words go to Reddit as they are, so its operators
work; Reddit matches words loosely, so what comes back is Reddit's ranking of loose matches. A page holds what a person
sees — a few results, fewer fields than a listing — and names where its next results are."""
from sns import reading
from sns.errors import SnsError

from sns.reddit import web
from sns.reddit.listing import read_pages, resolve_sort, window_of


def search(platform, invocation):
    options = invocation.options
    text = options['text']
    if not text.strip():
        raise SnsError('argument', 'Search text must not be empty.', 'Pass the words to search for.')
    kind = options.get('type') or 'posts'
    within = None
    if options.get('within'):
        if kind != 'posts':
            raise SnsError('argument', '--in searches posts inside one community.',
                           'Drop --in, or search --type posts.')
        within = web.require(web.parse_target(options['within']), 'search --in').sub
    if kind != 'posts' and (options.get('since') or options.get('until')):
        raise SnsError('argument', '--since and --until apply to posts.', 'Drop them, or search --type posts.')
    if kind in ('subs', 'users') and options.get('time'):
        raise SnsError('argument', '--time applies to posts and comments.', 'Drop it, or search --type posts or comments.')
    shown, sort, sort_words = resolve_sort(options, 'relevance')
    identity = {'sort': shown, 'time': options.get('time'), 'type': kind,
                'within': f'r/{within}' if within else None, 'nsfw': True if options.get('nsfw') else None}
    words = ['--type', kind] + sort_words + (['--time', options['time']] if options.get('time') else []) \
        + (['--in', f'r/{within}'] if within else []) + (['--nsfw'] if options.get('nsfw') else [])
    order = 'newest_first' if sort == 'new' else 'ranked'

    def request(after):
        if after is None:
            return web.route_search_page(text, kind, sort, options.get('time'), within, bool(options.get('nsfw')))
        if not after.startswith('/svc/shreddit/'):  # a fullname: the .json search's next page, which B6 replaced
            raise SnsError('argument', 'This continuation does not name a Reddit search page, so it cannot be followed.',
                           'Search again: run the same reddit search without --after (with --out, a new path).')
        return web.route_search_next(*web.search_next_request(after), kind)

    def read(connection, state, out):
        return read_pages(connection, state, out, request=request, command='search', target=text, identity=identity,
                          words=words, order=order)[0]

    return reading.run(platform, invocation, command='search', target=text, identity=identity, reader=read,
                       window=window_of(options, order))
