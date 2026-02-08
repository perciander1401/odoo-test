# -*- coding: utf-8 -*-
from odoo import models, fields, api


class HelloWorld(models.Model):
    _name = 'hello.world'
    _description = 'Hello World Model'

    name = fields.Char(string='Name', required=True)
    message = fields.Text(string='Message')
    greeting = fields.Char(string='Greeting', compute='_compute_greeting', store=True)
    active = fields.Boolean(string='Active', default=True)

    @api.depends('name')
    def _compute_greeting(self):
        for record in self:
            if record.name:
                record.greeting = f'Hello, {record.name}!'
            else:
                record.greeting = 'Hello, World!'
