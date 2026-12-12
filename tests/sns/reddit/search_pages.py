"""Reddit's search page, written by hand in the shape the site serves it (observed 2026-12-12): each result a unit the
page marks for its telemetry (view-events="search/view/<kind>") with a JSON context naming its ids, the rest in the
unit's markup; the next results named by a faceplate-partial; "no results" by search-error-message. Only the parts the
skill reads are written, plus a little of what surrounds them (an ad, a side list of communities) that it must skip."""
import html
import json


def _context(value):
    return html.escape(json.dumps(value), quote=True)


def post(ident, title='A title', sub='example', author='author_a', author_id='t2_a1', at='2026-12-10T08:00:00+0000',
         votes=12, comments=3, nsfw=False, spoiler=False, snippet=None, vote_word=None):
    context = {'action_info': {'position': 0, 'type': 'post'},
               'post': {'id': f't3_{ident}', 'nsfw': nsfw, 'spoiler': spoiler, 'title': title},
               'profile': {'id': author_id, 'name': author},
               'search': {'sort': 'RELEVANCE', **({'snippet': snippet} if snippet else {})},
               'subreddit': {'id': 't5_s1', 'name': sub, 'nsfw': False}}
    link = f'/r/{sub}/comments/{ident}/a_title/'
    return (f'<search-telemetry-tracker data-faceplate-tracking-context="{_context(context)}" '
            f'view-events="search/view/post"><div>'
            f'<search-telemetry-tracker data-faceplate-tracking-context="{_context(context)}" click-events="search/click/post">'
            f'<h2><a data-testid="post-title" href="{link}" aria-label="{html.escape(title)}">{html.escape(title)}</a></h2>'
            f'</search-telemetry-tracker><div data-testid="sdui-post-unit"><a href="/r/{sub}/">r/{sub}</a> · '
            f'<faceplate-timeago format="narrow" ts="{at}"></faceplate-timeago>'
            f'<a data-testid="post-title-text" href="{link}">{html.escape(title)}</a>'
            f'<div data-testid="search-counter-row"><span><faceplate-number number="{votes}" pretty></faceplate-number> '
            f'{vote_word or "votes"}</span>·<span><faceplate-number number="{comments}" pretty></faceplate-number> '
            f'comments</span></div></div></div></search-telemetry-tracker><hr>')


def ad():
    context = {'action_info': {'type': 'ad_post'}, 'post': {'id': 't3_ad1', 'title': 'Buy this'}}
    return (f'<search-telemetry-tracker data-faceplate-tracking-context="{_context(context)}" '
            f'view-events="search/view/post"><a data-testid="post-title" href="/r/ads/comments/ad1/x/">Buy</a>'
            f'</search-telemetry-tracker>')


def comment(ident, post_id='p1', post_title='The post', sub='example', author='replier', text='<p>First part.</p>'
            '<p>See <a href="https://example.com/doc">the doc</a> &amp; more.</p>', post_at='2026-12-01T00:00:00+0000',
            at='2026-12-02T09:30:00+0000', votes=7, post_votes=99, post_comments=40):
    context = {'action_info': {'position': 0, 'type': 'comment'}, 'comment': {'id': f't1_{ident}', 'post_id': f't3_{post_id}'},
               'post': {'id': f't3_{post_id}', 'title': post_title}, 'subreddit': {'id': 't5_s1', 'name': sub}}
    thread = f'/r/{sub}/comments/{post_id}/the_post/'
    return (f'<search-telemetry-tracker data-faceplate-tracking-context="{_context(context)}" '
            f'view-events="search/view/comment"><div data-testid="search-sdui-comment-unit">'
            f'<a href="{thread}">{html.escape(post_title)}</a><a href="/r/{sub}/">r/{sub}</a> · '
            f'<faceplate-timeago ts="{post_at}" short></faceplate-timeago><h2>{html.escape(post_title)}</h2>'
            f'<div data-testid="search-comment-content"><faceplate-hovercard label="{author} details">'
            f'<a href="#">{author}</a><div slot="content"><faceplate-partial '
            f'src="/svc/shreddit/user-hover-card/{author}?commentId=t1_{ident}"></faceplate-partial></div>'
            f'</faceplate-hovercard> · <faceplate-timeago ts="{at}" short></faceplate-timeago>'
            f'<a href="{thread}{ident}/"></a><shreddit-stop-propagation><span id="comment-content-t3_{post_id}">'
            f'<div id="search-comment-t1_{ident}-post-rtjson-content" dir="auto">{text}</div></span>'
            f'</shreddit-stop-propagation>'
            + (f'<p><span><faceplate-number number="{votes}" pretty></faceplate-number> votes</span></p>'
               if votes is not None else '') +
            f'</div><a href="{thread}">Go To Thread</a><div data-testid="search-counter-row"><span>'
            f'<faceplate-number number="{post_votes}" pretty></faceplate-number> votes</span>·<span>'
            f'<faceplate-number number="{post_comments}" pretty></faceplate-number> comments</span></div></div>'
            f'</search-telemetry-tracker><hr>')


def community(ident, name, visitors=1200, description='A place for <b>notes</b>.', nsfw=False):
    context = {'action_info': {'position': 0}, 'subreddit': {'id': f't5_{ident}', 'name': name, 'nsfw': nsfw}}
    return (f'<search-telemetry-tracker data-faceplate-tracking-context="{_context(context)}" '
            f'view-events="search/view/subreddit"><div data-testid="search-community"><a href="/r/{name}/">{name}</a>'
            f'<h2><span data-testid="search-community-title">r/{name}</span></h2><div><span><faceplate-number '
            f'number="{visitors}" pretty></faceplate-number> weekly visitors</span></div>'
            f'<p data-testid="search-subreddit-desc-text">{description}</p></div></search-telemetry-tracker>')


def person(ident, name, karma=5):
    context = {'action_info': {'position': 0}, 'profile': {'id': f't2_{ident}', 'name': name}}
    return (f'<search-telemetry-tracker data-faceplate-tracking-context="{_context(context)}" '
            f'view-events="search/view/people"><div data-testid="search-author"><a href="/user/{name}/">{name}</a>'
            f'<h2><span data-testid="nameplate">u/{name}</span></h2><p><span><faceplate-number number="{karma}" pretty>'
            f'</faceplate-number> karma </span></p></div></search-telemetry-tracker>')


def page(*units, following=None, empty=False, side=''):
    """A whole document: the results in order, a side list (units of other kinds the page also shows), and the next
    results' address when there is one."""
    tail = (f'<faceplate-partial loading="lazy" src="{html.escape(following)}"><div></div></faceplate-partial>'
            if following else '')
    none = ('<div data-testid="search-error-message">Hm...we couldn&rsquo;t find any results for &quot;x&quot;</div>'
            if empty else '')
    return ('<!DOCTYPE html><html><body><faceplate-partial src="/svc/shreddit/hamburger-menu"></faceplate-partial>'
            f'<main>{none}{"".join(units)}{tail}</main><aside>{side}</aside></body></html>')
