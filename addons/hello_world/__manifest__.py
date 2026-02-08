# -*- coding: utf-8 -*-
{
    'name': 'Hello World',
    'version': '19.0.1.0.0',
    'category': 'Tools',
    'summary': 'A simple Hello World module to test Odoo module development',
    'description': """
Hello World Module
==================
This is a simple test module to verify that custom module development
is working correctly in the Odoo 19 environment.

Features:
- Basic model with name and message fields
- Simple list and form views
- Menu entry under Settings
    """,
    'author': 'Development Team',
    'website': '',
    'license': 'LGPL-3',
    'depends': ['base'],
    'data': [
        'security/ir.model.access.csv',
        'views/hello_world_views.xml',
    ],
    'demo': [],
    'installable': True,
    'application': True,
    'auto_install': False,
}
