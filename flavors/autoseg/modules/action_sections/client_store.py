"""Actions for the client storefront section."""
from .common import a

ACTIONS = (
    a('client-store.open', 'client-store', 'Loja pública', 'work_item.view', 'catalogo_publico_web',
      'list', '', '/loja', priority='primary', surfaces=('web',),
      reason='Client storefront is web-only; no authenticated GTK client mode exists.'),
)
