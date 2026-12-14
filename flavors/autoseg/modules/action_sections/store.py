"""Actions for the provider storefront section."""
from .common import a

ACTIONS = (
    a('store.open', 'store', 'Loja pública', '*', 'catalogo_publico_web', 'list', '', '/loja',
      priority='primary', surfaces=('web',),
      reason='Public storefront is a web surface; GTK provider phase has no storefront page.'),
)
