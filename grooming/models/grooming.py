# -*- coding: utf-8 -*-
"""
Pet Grooming Models
Refactored to support Species -> Package -> Size/Age pricing and extra charges.
"""

from odoo import models, fields, api
from odoo.exceptions import ValidationError
from datetime import datetime, timedelta
from markupsafe import Markup
import logging

_logger = logging.getLogger(__name__)


class GroomingService(models.Model):
    """Grooming Service / Package Definition"""
    _name = 'grooming.service'
    _description = 'Grooming Service/Package'
    _order = 'sequence, name'
    
    name = fields.Char(string='Service/Package Name', required=True)
    description = fields.Text(string='Description', help='Details of what is included')
    sequence = fields.Integer(default=10)
    
    # Type of service
    is_addon = fields.Boolean(string='Is Add-on Treatment', default=False)
    
    # Pricing Matrix for Packages (if not addon)
    price_line_ids = fields.One2many('grooming.price', 'service_id', string='Pricing Rules')
    
    # Add-on Pricing (Fixed)
    addon_price = fields.Float(string='Add-on Price (with grooming)', default=0.0)
    addon_standalone_price = fields.Float(string='Standalone Price', default=0.0)
    
    # Link to product for billing
    product_id = fields.Many2one('product.product', string='Billing Product',
        help='Product used for invoicing this service')
    
    active = fields.Boolean(default=True)
    
    @api.model
    def create(self, vals):
        res = super(GroomingService, self).create(vals)
        if res.product_id and not res.product_id.available_in_pos:
             res.product_id.sudo().write({'available_in_pos': True})
        return res

    def write(self, vals):
        res = super(GroomingService, self).write(vals)
        if 'product_id' in vals:
            for rec in self:
                if rec.product_id and not rec.product_id.available_in_pos:
                    rec.product_id.sudo().write({'available_in_pos': True})
        return res
    
    def get_price(self, species, category, with_grooming=True):
        """Get price based on context"""
        self.ensure_one()
        if self.is_addon:
            return self.addon_price if with_grooming else self.addon_standalone_price
        
        # Find matching price rule
        rule = self.price_line_ids.filtered(
            lambda r: r.species == species and r.size_category == category
        )
        return rule[0].price if rule else 0.0


class GroomingStation(models.Model):
    """Grooming Station / Table Resource"""
    _name = 'grooming.station'
    _description = 'Grooming Station / Table'
    _order = 'branch, sequence, name'

    name = fields.Char(string='Station Name', required=True)
    code = fields.Char(string='Code', required=True)
    branch = fields.Selection([
        ('masaki', 'Masaki (Slipway)'),
        ('mikocheni', 'Mikocheni'),
    ], string='Branch Location', default='masaki', required=True)
    station_type = fields.Selection([
        ('table', 'Grooming Table'),
        ('tub', 'Bath & Wash Tub'),
    ], string='Station Type', default='table', required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    color = fields.Integer(string='Color Index', default=1)
    capacity = fields.Integer(string='Capacity', default=1)
    notes = fields.Text(string='Notes')

    def is_available(self, start_dt, end_dt, exclude_appointment_id=None):
        """Check if station has any active overlapping appointment"""
        self.ensure_one()
        domain = [
            ('station_id', '=', self.id),
            ('state', 'not in', ('cancelled', 'completed')),
            ('appointment_date', '<', end_dt),
            ('appointment_end_date', '>', start_dt),
        ]
        if exclude_appointment_id:
            domain.append(('id', '!=', exclude_appointment_id))
        return self.env['grooming.appointment'].sudo().search_count(domain) == 0


class GroomingPrice(models.Model):
    """Pricing Matrix for Grooming Packages"""
    _name = 'grooming.price'
    _description = 'Grooming Price Rule'
    _order = 'species, size_category'
    
    service_id = fields.Many2one('grooming.service', string='Package', required=True, ondelete='cascade')
    
    species = fields.Selection([
        ('dog', 'Dog'),
        ('cat', 'Cat'),
        ('small_animal', 'Small Animal'),
    ], string='Species', required=True)
    
    size_category = fields.Selection([
        # Dog Sizes
        ('mini', 'Mini Breed'),
        ('small', 'Small Breed'),
        ('medium', 'Medium Breed'),
        ('large', 'Large Breed'),
        # Cat Ages
        ('kitten', 'Kitten (2-7 mo)'),
        ('adult', 'Adult Cat (7+ mo)'),
        ('senior', 'Senior Cat (5+ yr)'),
        ('hamster', 'Hamster'),
        ('junior_rabbit', 'Junior Rabbit (0-6 mo)'),
        ('adult_rabbit', 'Adult Rabbit (6+ mo)'),
        ('guinea_pig', 'Guinea Pig'),
    ], string='Size / Age Category', required=True)
    
    price = fields.Float(string='Price', required=True)


class GroomingAppointment(models.Model):
    """Grooming appointment booking"""
    _name = 'grooming.appointment'
    _description = 'Grooming Appointment'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'appointment_date desc, id desc'
    
    name = fields.Char(string='Reference', compute='_compute_name', store=True)
    
    # Customer Information
    partner_id = fields.Many2one('res.partner', string='Customer', required=True, tracking=True)
    customer_phone = fields.Char(string='Phone', related='partner_id.phone', readonly=False)
    customer_email = fields.Char(string='Email', related='partner_id.email', readonly=False)
    
    # Pet Information
    pet_id = fields.Many2one('grooming.pet', string='Pet Profile', tracking=True)
    pet_name = fields.Char(string="Pet's Name", required=True, compute='_compute_pet_info', store=True, readonly=False)
    pet_type = fields.Selection([
        ('dog', 'Dog'),
        ('cat', 'Cat'),
        ('small_animal', 'Small Animal'),
        ('bird', 'Bird'),
        ('fish', 'Fish'),
        ('other', 'Other'),
    ], string='Pet Species', default='dog', required=True, compute='_compute_pet_info', store=True, readonly=False)
    
    pet_category = fields.Selection([
        # Dog Sizes
        ('mini', 'Mini Breed'),
        ('small', 'Small Breed'),
        ('medium', 'Medium Breed'),
        ('large', 'Large Breed'),
        # Cat Ages
        ('kitten', 'Kitten (2-7 mo)'),
        ('adult', 'Adult Cat (7+ mo)'),
        ('senior', 'Senior Cat (5+ yr)'),
        ('hamster', 'Hamster'),
        ('junior_rabbit', 'Junior Rabbit (0-6 mo)'),
        ('adult_rabbit', 'Adult Rabbit (6+ mo)'),
        ('guinea_pig', 'Guinea Pig'),
    ], string='Size / Age Category', required=True)
    
    # Service Selection
    service_type = fields.Selection([
        ('full_grooming', 'Full Grooming'),
        ('treatments_only', 'Treatments Only'),
    ], string='Service Type', default='full_grooming', required=True)
    
    service_id = fields.Many2one(
        'grooming.service', 
        string='Package',
        domain=[('is_addon', '=', False)]
    )
    
    addon_ids = fields.Many2many(
        'grooming.service',
        'grooming_appointment_addon_rel',
        'appointment_id',
        'service_id',
        string='Additional Treatments',
        domain=[('is_addon', '=', True)]
    )
    
    # Extra Charges & Policy
    has_detangling = fields.Boolean(string='Detangling Required')
    has_handling = fields.Boolean(string='Handling Fee Applied')
    late_pickup_hours = fields.Integer(string='Late Pickup Hours', default=0)
    
    # Scheduling & Station Allocation
    branch = fields.Selection([
        ('masaki', 'Masaki (Slipway)'),
        ('mikocheni', 'Mikocheni'),
    ], string='Branch Location', default='masaki', required=True, tracking=True)
    station_id = fields.Many2one(
        'grooming.station',
        string='Station / Table',
        domain="[('branch', '=', branch), ('active', '=', True)]",
        tracking=True
    )
    appointment_date = fields.Datetime(string='Appointment Date & Time', required=True, tracking=True)
    duration_hours = fields.Float(
        string='Estimated Duration (Hours)',
        compute='_compute_duration',
        store=True,
        readonly=False
    )
    appointment_end_date = fields.Datetime(
        string='Scheduled End Time',
        compute='_compute_end_date',
        store=True
    )
    preferred_time = fields.Char(string='Preferred Time Slot')
    is_walkin_reserved = fields.Boolean(
        string='Reserved Walk-in Slot',
        default=False,
        help='Reserved offline for urgent walk-in arrivals.'
    )
    is_walkin = fields.Boolean(
        string='Is Walk-in Customer',
        default=False
    )
    
    # Pricing
    total_price = fields.Float(string='Total Price', compute='_compute_total', store=True)
    price_details = fields.Html(string='Price Details', compute='_compute_price_details')
    currency_id = fields.Many2one(
        'res.currency',
        default=lambda self: self.env.company.currency_id
    )
    
    # Notes
    notes = fields.Text(string='Special Requests')
    
    # Status
    state = fields.Selection([
        ('pending', 'Pending'),
        ('confirmed', 'Confirmed'),
        ('checked_in', 'Checked In'),
        ('in_progress', 'Grooming In Progress'),
        ('halfway', 'Halfway Done'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ], string='Status', default='pending', tracking=True)
    
    reminder_sent = fields.Boolean(string="Reminder Sent", default=False, copy=False)
    
    sale_order_id = fields.Many2one('sale.order', string='Sales Order', copy=False)
    pos_order_id = fields.Many2one('pos.order', string='POS Order', copy=False)
    invoice_count = fields.Integer(compute='_compute_invoice_count', string='Invoice Count')
    
    appt_payment_status = fields.Selection([
        ('paid', 'Paid'),
        ('not_paid', 'Not Paid')
    ], string='Payment Status', compute='_compute_payment_info', store=True)
    appt_payment_method = fields.Char(string='Payment Method', compute='_compute_payment_info', store=True)

    # Online Booking & Selcom Gateway Integration
    booking_source = fields.Selection([
        ('pos', 'Store Walk-in / POS'),
        ('website_nextjs', 'Online Website (stephanspetstore.co.tz)'),
        ('website_odoo', 'Odoo Web Portal'),
        ('whatsapp', 'WhatsApp Direct'),
    ], string='Booking Source', default='pos', tracking=True)

    # WhatsApp alert to the booked branch for online bookings (see _cron_send_branch_alerts).
    # 'none' for everything that existed before this feature, so old bookings never alert.
    branch_alert_state = fields.Selection([
        ('none', 'Not needed'),
        ('pending', 'Queued'),
        ('sent', 'Sent'),
        ('failed', 'Failed'),
    ], string='Branch WhatsApp Alert', default='none', copy=False, readonly=True)

    selcom_payment_method = fields.Selection([
        ('counter', 'Pay at Salon Counter'),
        ('selcom_online', 'Selcom Mobile Money / Card'),
    ], string='Payment Option', default='counter', tracking=True)

    online_payment_status = fields.Selection([
        ('unpaid', 'Unpaid'),
        ('pending', 'Pending Selcom Confirmation'),
        ('deposit_paid', 'Deposit Paid'),
        ('fully_paid', 'Fully Paid'),
        ('failed', 'Payment Failed / Expired'),
    ], string='Online Payment Status', default='unpaid', tracking=True)

    selcom_order_id = fields.Char(string='Selcom Order Reference', copy=False, tracking=True)
    selcom_trans_id = fields.Char(string='Selcom Transaction ID', copy=False, tracking=True)
    selcom_phone = fields.Char(string='Selcom Payer Phone', help='Phone number used for M-Pesa / Tigo / Airtel prompt')
    deposit_amount = fields.Float(string='Deposit Amount Paid', default=0.0, tracking=True)

    @api.depends('sale_order_id.invoice_ids.payment_state', 'pos_order_id.state', 'pos_order_id.payment_ids')
    def _compute_payment_info(self):
        for rec in self:
            status = 'not_paid'
            method = ''
            
            if rec.pos_order_id:
                if rec.pos_order_id.state in ['paid', 'done', 'invoiced']:
                    status = 'paid'
                    if rec.pos_order_id.payment_ids:
                        methods = [p.payment_method_id.name for p in rec.pos_order_id.payment_ids if p.payment_method_id]
                        method = ', '.join(set(methods))
            elif rec.sale_order_id:
                invoices = rec.sale_order_id.invoice_ids.filtered(lambda i: i.state == 'posted' and i.payment_state in ['in_payment', 'paid'])
                if invoices:
                    status = 'paid'
                    # Retrieve the payment method by traversing account.payment from invoice
                    methods = []
                    try:
                        payments = []
                        for inv in rec.sale_order_id.invoice_ids:
                            if hasattr(inv, '_get_reconciled_payments'):
                                payments.extend(inv._get_reconciled_payments())
                        if payments:
                            methods = [p.journal_id.name for p in payments if p.journal_id]
                    except Exception as e:
                        _logger.error(f"Error fetching payment method: {e}")
                    if methods:
                        method = ', '.join(set(methods))
                    else:
                        method = 'Paid via Invoice'
                        
            rec.appt_payment_status = status
            rec.appt_payment_method = method
    
    # Dynamic Policy Display
    policy_description = fields.Html(string='Policy Charges', compute='_compute_policy_description')
    
    # Audit
    create_date = fields.Datetime(string='Booked On', readonly=True)
    
    @api.depends('pet_id')
    def _compute_pet_info(self):
        for rec in self:
            if rec.pet_id:
                rec.pet_name = rec.pet_id.name
                rec.pet_type = rec.pet_id.species

    def _compute_policy_description(self):
        """Generate policy text based on current settings"""
        config = self.env['ir.config_parameter'].sudo()
        detangling = config.get_float('grooming.detangling_fee', default=100000.0)
        handling = config.get_float('grooming.handling_fee', default=20000.0)
        late_pickup = config.get_float('grooming.late_pickup_fee', default=20000.0)
        
        for rec in self:
            rec.policy_description = f"""
                <p><strong>Policy Charges:</strong></p>
                <ul>
                    <li>Detangling: +{detangling:,.0f} TZS</li>
                    <li>Handling Fee: +{handling:,.0f} TZS</li>
                    <li>Late Pickup: +{late_pickup:,.0f} TZS/hour</li>
                </ul>
            """
    
    @api.depends('pet_name', 'partner_id', 'appointment_date', 'branch')
    def _compute_name(self):
        for rec in self:
            year = rec.appointment_date.strftime('%Y') if rec.appointment_date else fields.Date.today().strftime('%Y')
            branch_code = 'MKN' if rec.branch == 'mikocheni' else 'MSK'
            if rec.name and rec.name.startswith('GRM-') and (rec.name.endswith('-MSK') or rec.name.endswith('-MKN')):
                continue
            if rec.id:
                rec.name = f"GRM-{year}-{rec.id}-{branch_code}"
            else:
                rec.name = f"GRM-{year}-New-{branch_code}"
    
    @api.onchange('pet_type')
    def _onchange_pet_type(self):
        """Reset category if species changes"""
        self.pet_category = False
        
    @api.depends('service_type', 'service_id', 'addon_ids', 'pet_category', 
                 'has_detangling', 'has_handling', 'late_pickup_hours', 'pet_type')
    def _compute_price_details(self):
        """Generate detailed breakdown of costs"""
        for rec in self:
            lines = []
            
            # 1. Base Package
            if rec.service_type == 'full_grooming' and rec.service_id and rec.pet_type and rec.pet_category:
                price = rec.service_id.get_price(rec.pet_type, rec.pet_category, with_grooming=True)
                lines.append(f"<li><strong>{rec.service_id.name}</strong> ({rec.pet_category}): {price:,.0f} TZS</li>")
            
            # 2. Add-ons
            for addon in rec.addon_ids:
                price = addon.get_price(rec.pet_type, rec.pet_category, with_grooming=(rec.service_type == 'full_grooming'))
                lines.append(f"<li>{addon.name}: {price:,.0f} TZS</li>")

            # 3. Extras
            config = self.env['ir.config_parameter'].sudo()
            detangling_fee = config.get_float('grooming.detangling_fee', default=100000.0)
            handling_fee = config.get_float('grooming.handling_fee', default=20000.0)
            late_pickup_fee = config.get_float('grooming.late_pickup_fee', default=20000.0)

            if rec.has_detangling:
                lines.append(f"<li>Detangling Fee: {detangling_fee:,.0f} TZS</li>")
            
            if rec.has_handling:
                lines.append(f"<li>Handling Fee: {handling_fee:,.0f} TZS</li>")
                
            if rec.late_pickup_hours > 0:
                cost = rec.late_pickup_hours * late_pickup_fee
                lines.append(f"<li>Late Pickup ({rec.late_pickup_hours} hrs): {cost:,.0f} TZS</li>")

            if lines:
                rec.price_details = "<ul style='margin-bottom: 0; padding-left: 20px;'>" + "".join(lines) + "</ul>"
            else:
                rec.price_details = "<span class='text-muted'>No charges applied</span>"

    @api.depends('service_type', 'service_id', 'addon_ids', 'pet_category', 
                 'has_detangling', 'has_handling', 'late_pickup_hours', 'pet_type')
    def _compute_total(self):
        """Calculate total price based on matrix + extras"""
        for rec in self:
            total = 0.0
            
            # 1. Base Package Price
            if rec.service_type == 'full_grooming' and rec.service_id and rec.pet_type and rec.pet_category:
                total += rec.service_id.get_price(rec.pet_type, rec.pet_category, with_grooming=True)
            
            # 2. Add-ons
            for addon in rec.addon_ids:
                total += addon.get_price(
                    rec.pet_type, # Species doesn't affect addon fixed price usually, but passed for consistency
                    rec.pet_category,
                    with_grooming=(rec.service_type == 'full_grooming')
                )
                
            # 3. Extra Charges config
            config = self.env['ir.config_parameter'].sudo()
            detangling_fee = config.get_float('grooming.detangling_fee', default=100000.0)
            handling_fee = config.get_float('grooming.handling_fee', default=20000.0)
            late_pickup_fee = config.get_float('grooming.late_pickup_fee', default=20000.0)

            if rec.has_detangling:
                total += detangling_fee
            
            if rec.has_handling:
                total += handling_fee
                
            if rec.late_pickup_hours > 0:
                total += (rec.late_pickup_hours * late_pickup_fee)
            
            rec.total_price = total
    
    @api.depends('pet_type', 'pet_category', 'service_id', 'has_detangling', 'has_handling')
    def _compute_duration(self):
        for rec in self:
            duration = 1.0  # Default 1 hr
            if rec.pet_type == 'dog':
                is_standard = rec.service_id and 'standard' in (rec.service_id.name or '').lower()
                if rec.pet_category in ('mini', 'small'):
                    duration = 1.0 if is_standard else 1.5
                elif rec.pet_category == 'medium':
                    duration = 1.5 if is_standard else 2.0
                elif rec.pet_category == 'large':
                    duration = 2.0 if is_standard else 2.5
                else:
                    duration = 1.5
            elif rec.pet_type == 'cat':
                duration = 1.0
            elif rec.pet_type == 'small_animal':
                duration = 1.0

            if rec.has_detangling:
                duration += 0.5  # +30 min for detangling
            if rec.has_handling:
                duration += 0.5  # +30 min for behavioral handling

            rec.duration_hours = duration

    @api.depends('appointment_date', 'duration_hours')
    def _compute_end_date(self):
        for rec in self:
            if rec.appointment_date and rec.duration_hours:
                rec.appointment_end_date = rec.appointment_date + timedelta(hours=rec.duration_hours)
            elif rec.appointment_date:
                rec.appointment_end_date = rec.appointment_date + timedelta(hours=1.0)
            else:
                rec.appointment_end_date = False

    @api.constrains('station_id', 'appointment_date', 'appointment_end_date', 'state')
    def _check_station_overlap(self):
        for rec in self:
            if not rec.station_id or not rec.appointment_date or not rec.appointment_end_date:
                continue
            if rec.state in ('cancelled', 'completed'):
                continue
            domain = [
                ('id', '!=', rec.id),
                ('station_id', '=', rec.station_id.id),
                ('state', 'not in', ('cancelled', 'completed')),
                ('appointment_date', '<', rec.appointment_end_date),
                ('appointment_end_date', '>', rec.appointment_date),
            ]
            overlap = self.search(domain, limit=1)
            if overlap:
                raise ValidationError(
                    f"Table Conflict: Station '{rec.station_id.name}' is already booked from "
                    f"{overlap.appointment_date.strftime('%H:%M')} to "
                    f"{overlap.appointment_end_date.strftime('%H:%M')} for "
                    f"'{overlap.pet_name}' ({overlap.name}). Please assign another station or time slot."
                )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('station_id') and vals.get('appointment_date'):
                branch = vals.get('branch', 'masaki')
                stations = self.env['grooming.station'].search([
                    ('branch', '=', branch),
                    ('active', '=', True)
                ], order='sequence, id')
                
                appt_start = fields.Datetime.to_datetime(vals['appointment_date'])
                duration = vals.get('duration_hours') or 1.5
                appt_end = appt_start + timedelta(hours=duration)
                
                for st in stations:
                    domain = [
                        ('station_id', '=', st.id),
                        ('state', 'not in', ('cancelled', 'completed')),
                        ('appointment_date', '<', appt_end),
                        ('appointment_end_date', '>', appt_start),
                    ]
                    if not self.search_count(domain):
                        vals['station_id'] = st.id
                        break
        return super(GroomingAppointment, self).create(vals_list)

    @api.model
    def _cron_release_walkin_buffers(self):
        """Auto-release unclaimed walk-in buffer slots at 6:00 PM for the next day."""
        now = datetime.now()
        tomorrow_start = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        tomorrow_end = tomorrow_start + timedelta(days=1)
        
        unclaimed = self.search([
            ('is_walkin_reserved', '=', True),
            ('partner_id', '=', False),
            ('state', 'in', ('pending',)),
            ('appointment_date', '>=', tomorrow_start),
            ('appointment_date', '<', tomorrow_end),
        ])
        if unclaimed:
            unclaimed.write({'is_walkin_reserved': False})
            _logger.info(f"Released {len(unclaimed)} walk-in slots for tomorrow.")

    @api.constrains('appointment_date')
    def _check_appointment_date(self):
        """Validate appointment date (no Sundays)"""
        for rec in self:
            if rec.appointment_date:
                if rec.appointment_date.weekday() == 6:  # Sunday
                    raise ValidationError("We are closed on Sundays. Please choose another day.")
                if rec.appointment_date < datetime.now():
                    raise ValidationError("Appointment date cannot be in the past.")
    
    def action_confirm(self):
        """Confirm appointment, create order, and send notifications"""
        self.ensure_one()
        self.write({'state': 'confirmed'})
        
        # 1. Auto-Create Sales Order
        if not self.sale_order_id:
            self.action_create_sale_order()
            
        # Auto-Confirm Sales Order
        if self.sale_order_id and self.sale_order_id.state in ['draft', 'sent']:
            self.sale_order_id.action_confirm()
            
        # 2. Send Confirmation Email
        template = self.env.ref('grooming.email_template_grooming_confirmed', raise_if_not_found=False)
        if template:
            template.send_mail(self.id, force_send=True)
        
        # 3. Log Note
        self.message_post(body="Appointment confirmed. Sales Order created and confirmation email sent.")

    def action_check_in(self):
        self.ensure_one()
        self.write({'state': 'checked_in'})

    def action_start(self):
        self.write({'state': 'in_progress'})

    def action_halfway(self):
        self.ensure_one()
        self.write({'state': 'halfway'})

    def action_complete(self):
        self.write({'state': 'completed'})
        try:
            self.action_notify_madam_lucy()
        except Exception as e:
            _logger.warning("Could not auto-send notification to Madam on appointment complete: %s", e)

    def action_notify_madam_lucy(self):
        """Send grooming completion report to Madam Lucy (WhatsApp + Odoo Admin Panel)."""
        self.ensure_one()
        import requests
        from urllib.parse import quote

        pet_name = self.pet_name or "Pet"
        client_name = self.partner_id.name or "Client"
        service_name = self.service_id.name or "Signature Package"
        if "super" in service_name.lower():
            service_name = "Signature Package"
        elif "standard" in service_name.lower():
            service_name = "Essential Package"

        # Format breed & size
        pet_type_label = dict(self._fields['pet_type'].selection).get(self.pet_type, 'Dog') if self.pet_type else 'Dog'
        size_label = dict(self._fields['pet_category'].selection).get(self.pet_category, '') if self.pet_category else ''
        pet_desc = f"{pet_type_label} - {size_label}" if size_label else pet_type_label

        styling_note = "full haircut and topknot styling" if "signature" in service_name.lower() or "super" in service_name.lower() else "essential care & bath"

        total_val = self.pos_order_id.amount_total if self.pos_order_id else self.total_price
        amount_formatted = f"{total_val:,.0f}" if total_val else "80,000"

        pos_ref = self.pos_order_id.name or self.pos_order_id.pos_reference or "Stephan's Pet Store Masaki"
        pos_id_str = f" (ID: {self.pos_order_id.id})" if self.pos_order_id else ""
        appointment_ref = self.name or f"GRM-{self.id}"

        sender_name = "Maria"

        # The exact message template requested
        message_text = (
            f"Good morning Madam,\n\n"
            f"At Grooming Studio, we received the dog {pet_name}, brought in by his owner ({client_name}):\n\n"
            f"His {service_name} service ({styling_note}) was completed smoothly and to high standards.\n"
            f"I have made sure his bill is fully entered and closed in the Point of Sale system:\n\n"
            f"🐾 Client: {client_name}\n"
            f"🐕 Pet: {pet_name} ({pet_desc})\n"
            f"✂️ Service: {service_name}\n"
            f"💰 Amount: TZS {amount_formatted} (Paid & Closed)\n"
            f"🧾 POS Order: {pos_ref}{pos_id_str}\n"
            f"📋 Appointment Ref: {appointment_ref}\n\n"
            f"Both post-grooming photos have also been attached directly to the transaction record in Odoo.\n\n"
            f"The work was completed with great care and the client is very happy, Madam.\n\n"
            f"{sender_name}"
        )

        # 1. Post to Odoo Admin Panel (Chatter)
        chatter_html = (
            f"<div style='font-family: sans-serif; font-size: 13px; line-height: 1.5; color: #222;'>"
            f"<p><b>Good morning Madam,</b></p>"
            f"<p>At Grooming Studio, we received the dog <b>{pet_name}</b>, brought in by his owner (<b>{client_name}</b>):</p>"
            f"<p>His <b>{service_name}</b> service ({styling_note}) was completed smoothly and to high standards.<br/>"
            f"I have made sure his bill is fully entered and closed in the Point of Sale system:</p>"
            f"<ul style='list-style: none; padding-left: 0;'>"
            f"<li>🐾 <b>Client:</b> {client_name}</li>"
            f"<li>🐕 <b>Pet:</b> {pet_name} ({pet_desc})</li>"
            f"<li>✂️ <b>Service:</b> {service_name}</li>"
            f"<li>💰 <b>Amount:</b> TZS {amount_formatted} (Paid &amp; Closed)</li>"
            f"<li>🧾 <b>POS Order:</b> {pos_ref}{pos_id_str}</li>"
            f"<li>📋 <b>Appointment Ref:</b> {appointment_ref}</li>"
            f"</ul>"
            f"<p>Both post-grooming photos have also been attached directly to the transaction record in Odoo.</p>"
            f"<p>The work was completed with great care and the client is very happy, Madam.</p>"
            f"<p><b>{sender_name}</b><br/><small style='color: #888;'>Grooming Head of Team</small></p>"
            f"</div>"
        )
        self.message_post(body=Markup(chatter_html), subtype_xmlid="mail.mt_comment")
        if self.pos_order_id and hasattr(self.pos_order_id, 'message_post'):
            self.pos_order_id.message_post(body=Markup(chatter_html), subtype_xmlid="mail.mt_comment")

        # 2. Activity / Notification for Madam Lucy in Admin Panel
        Users = self.env['res.users'].sudo()
        lucy_user = Users.search([('login', '=', 'lucy@stephanspetstore.co.tz')], limit=1) or \
                    Users.search([('name', 'ilike', 'lucy')], limit=1)
        if lucy_user:
            act_type = self.env.ref('mail.mail_activity_data_todo', raise_if_not_found=False)
            if act_type:
                self.env['mail.activity'].sudo().create({
                    'res_model_id': self.env['ir.model']._get_id('grooming.appointment'),
                    'res_id': self.id,
                    'activity_type_id': act_type.id,
                    'summary': f"Grooming Done: {pet_name} ({appointment_ref})",
                    'note': chatter_html,
                    'user_id': lucy_user.id,
                    'date_deadline': fields.Date.today(),
                })

        # 3. WhatsApp Notification via WaSender API
        # STRICT REQUIREMENT: Only to Madam:Number and Boss:Number (or Test Number in Test Mode). NEVER to client.
        ICP = self.env['ir.config_parameter'].sudo()
        api_key = ICP.get_param('stephans_whatsapp.api_key') or ICP.get_param('techovers_whatsapp.api_key')
        
        test_mode_str = ICP.get_param('grooming.test_mode', 'True')
        test_mode = str(test_mode_str).strip().lower() in ('true', '1', 'yes')
        test_phone = ICP.get_param('grooming.test_phone', '+254114882341')

        madam_phone = ICP.get_param('grooming.madam_phone') or ICP.get_param('grooming.bosslady_phone') or '+255786627873'
        boss_phone = ICP.get_param('grooming.boss_phone') or '+255719498263'

        def clean_e164(raw_p):
            if not raw_p:
                return None
            r = str(raw_p).strip()
            d = "".join(filter(str.isdigit, r))
            if not d:
                return None
            if r.startswith("+"):
                return "+" + d
            if len(d) == 10 and d.startswith("0") and d[1] in ("6", "7"):
                return "+255" + d[1:]
            if len(d) == 9 and d[0] in ("6", "7"):
                return "+255" + d
            if d.startswith("255") or d.startswith("254"):
                return "+" + d
            return "+" + d

        if test_mode and test_phone:
            recipients = [("Test (Fiston Ntare)", clean_e164(test_phone))]
        else:
            recipients = [
                ("Madam Lucy", clean_e164(madam_phone)),
                ("Boss (Stephan)", clean_e164(boss_phone)),
            ]

        delivered_list = []
        if api_key:
            for label, e164 in recipients:
                if not e164:
                    continue
                payload = {"to": e164, "text": message_text}
                try:
                    res = requests.post(
                        "https://wasenderapi.com/api/send-message",
                        json=payload,
                        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                        timeout=25,
                    )
                    if res.status_code < 300:
                        delivered_list.append(f"{label} ({e164})")
                        self.message_post(body=f"✅ WhatsApp report delivered to {label} ({e164}).")
                    else:
                        _logger.warning("WaSender API error for %s (%s): %s %s", label, e164, res.status_code, res.text)
                except Exception as e:
                    _logger.warning("Could not send WhatsApp report to %s (%s): %s", label, e164, e)

        status_msg = f"Delivered to {', '.join(delivered_list)}" if delivered_list else "Logged in Chatter"
        if test_mode:
            status_msg += " [TEST MODE]"

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Grooming Report Sent!',
                'message': f"Admin Panel updated and WhatsApp sent: {status_msg}.",
                'type': 'success',
                'sticky': False,
            }
        }

    action_notify_management = action_notify_madam_lucy

    def action_selcom_payment_success(self, trans_id=None, amount=None, raw_response=None):
        """Called when Selcom confirms payment for this appointment."""
        self.ensure_one()
        is_deposit = bool(amount and self.total_price and amount < self.total_price)
        status_val = 'deposit_paid' if is_deposit else 'fully_paid'
        vals = {
            'online_payment_status': status_val,
            'state': 'confirmed' if self.state == 'pending' else self.state,
        }
        if trans_id:
            vals['selcom_trans_id'] = trans_id
        if amount:
            vals['deposit_amount'] = amount
        self.write(vals)

        chatter_msg = (
            f"<div style='font-family: sans-serif; font-size: 13px;'>"
            f"<p><b>✅ Selcom Payment Confirmed</b></p>"
            f"<ul>"
            f"<li><b>Reference:</b> {self.selcom_order_id or self.name}</li>"
            f"<li><b>Transaction ID:</b> {trans_id or 'N/A'}</li>"
            f"<li><b>Amount Paid:</b> TZS {amount:,.0f} ({status_val.replace('_', ' ').title()})</li>"
            f"<li><b>Payer Phone:</b> {self.selcom_phone or self.customer_phone or 'N/A'}</li>"
            f"</ul>"
            f"</div>"
        )
        self.message_post(body=Markup(chatter_msg), subtype_xmlid="mail.mt_comment")
        return True

    def action_initiate_selcom_payment(self, msisdn=None, amount=None):
        """Initiate Selcom payment prompt (USSD push or hosted checkout)."""
        self.ensure_one()
        Terminal = self.env['selcom.pos.terminal'].sudo() if 'selcom.pos.terminal' in self.env else None
        terminal = Terminal.search([], limit=1) if Terminal else None

        ICP = self.env['ir.config_parameter'].sudo()
        pay_amount = amount or (self.total_price if self.total_price > 0 else 80000.0)
        payer_phone = msisdn or self.customer_phone or self.partner_id.phone or ''

        # Format phone to 255...
        digits = "".join(filter(str.isdigit, str(payer_phone)))
        if len(digits) == 10 and digits.startswith("0"):
            clean_msisdn = "255" + digits[1:]
        elif len(digits) == 9:
            clean_msisdn = "255" + digits
        else:
            clean_msisdn = digits

        order_id = self.name or f"GRM-{self.id}"
        self.write({
            'selcom_order_id': order_id,
            'selcom_phone': clean_msisdn,
            'online_payment_status': 'pending',
            'selcom_payment_method': 'selcom_online',
        })

        base_web_url = ICP.get_param('web.base.url', 'https://stephanspetstore.co.tz')
        payload = {
            "vendor": clean_msisdn,
            "order_id": order_id,
            "buyer_email": self.customer_email or "info@stephanspetstore.co.tz",
            "buyer_name": self.partner_id.name or self.customer_name or "Client",
            "buyer_phone": clean_msisdn,
            "amount": int(pay_amount),
            "currency": "TZS",
            "redirect_url": f"{base_web_url}/grooming/payment/success?order_id={order_id}",
            "cancel_url": f"{base_web_url}/grooming/payment/cancel?order_id={order_id}",
            "webhook": f"{base_web_url}/api/v1/grooming/selcom/webhook",
        }

        return {
            'success': True,
            'order_id': order_id,
            'amount': pay_amount,
            'msisdn': clean_msisdn,
            'payload': payload,
        }

    def action_send_review_prompt(self):
        """One-click WhatsApp Google Review prompt to customer upon service completion"""
        self.ensure_one()
        phone = self.customer_phone or self.partner_id.phone or self.partner_id.mobile
        if not phone:
            raise ValidationError("No customer phone number found to send review prompt.")
        import re
        from urllib.parse import quote
        clean_phone = re.sub(r'[^0-9]', '', str(phone))
        if clean_phone.startswith('0'):
            clean_phone = '255' + clean_phone[1:]
        elif not clean_phone.startswith('255') and len(clean_phone) == 9:
            clean_phone = '255' + clean_phone

        pet = self.pet_name or "your pet"
        review_url = "https://g.page/r/stephans-pet-store/review"
        msg = f"Hi {self.partner_id.name or 'there'}! Thank you for bringing {pet} to Stephan's Pet Store today for grooming. We hope {pet} looks and feels amazing! If you enjoyed our service, please leave us a 5-star review: {review_url}"
        whatsapp_url = f"https://wa.me/{clean_phone}?text={quote(msg)}"

        self.message_post(body=f"Sent Google Review prompt to {clean_phone} via WhatsApp.")
        return {
            'type': 'ir.actions.act_url',
            'url': whatsapp_url,
            'target': 'new',
        }

    # ------------------------------------------------------------------
    # Branch WhatsApp alerts for online bookings
    # ------------------------------------------------------------------
    # Branch WhatsApp numbers, overridable in Settings > Technical > System Parameters.
    BRANCH_ALERT_PARAMS = {
        'masaki': ('grooming.alert_whatsapp_masaki', '+255769324445'),
        'mikocheni': ('grooming.alert_whatsapp_mikocheni', '+255786627873'),
    }
    BRANCH_ALERT_MAX_AGE_HOURS = 24  # never send stale alerts (e.g. after a gateway outage)
    # Off switch. Alerts are OFF unless this system parameter is set to 1/true, so deploying
    # or restarting never sends WhatsApp messages by itself.
    BRANCH_ALERT_ENABLED_PARAM = 'grooming.branch_alerts_enabled'

    def _branch_alerts_enabled(self):
        from odoo.addons.whatsapp_connector.models.res_users import get_config_str
        value = (get_config_str(self.env, self.BRANCH_ALERT_ENABLED_PARAM, '') or '').strip().lower()
        return value in ('1', 'true', 'yes', 'on')

    def _queue_branch_alert(self):
        """Mark these bookings for a WhatsApp alert to their branch and wake the sender cron.

        Sending happens in the cron, not in the customer's booking request, so a slow or
        rate-limited gateway never delays the booking page and failures can be retried.
        """
        if not self._branch_alerts_enabled():
            return
        self.sudo().write({'branch_alert_state': 'pending'})
        cron = self.env.ref('grooming.ir_cron_grooming_branch_alerts', raise_if_not_found=False)
        if cron:
            cron.sudo()._trigger()

    def _branch_alert_number(self):
        self.ensure_one()
        from odoo.addons.whatsapp_connector.models.res_users import get_config_str
        key, default = self.BRANCH_ALERT_PARAMS.get(self.branch or '', (None, None))
        if not key:
            return False
        return (get_config_str(self.env, key, default) or default or '').strip()

    def _branch_alert_body(self):
        self.ensure_one()
        tz = 'Africa/Dar_es_Salaam'
        local = fields.Datetime.context_timestamp(self.with_context(tz=tz), self.appointment_date)
        branch = dict(self._fields['branch'].selection).get(self.branch, self.branch or '')
        size = dict(self._fields['pet_category'].selection).get(self.pet_category, self.pet_category or '')
        species = dict(self._fields['pet_type'].selection).get(self.pet_type, self.pet_type or '')
        website_names = {
            'grooming.grooming_service_standard': 'Essential',
            'grooming.grooming_service_super': 'Signature',
        }
        package = self.service_id.name or ''
        for xmlid, label in website_names.items():
            if self.service_id and self.service_id == self.env.ref(xmlid, raise_if_not_found=False):
                package = f"{label} ({self.service_id.name})"
        base_url = self.env['ir.config_parameter'].sudo()
        base_url = (base_url.get_str('web.base.url') if hasattr(base_url, 'get_str')
                    else base_url.get_param('web.base.url')) or ''
        lines = [
            "🐾 New website grooming booking",
            f"{self.name} · {branch}",
            f"{local:%a} {local.day} {local:%b}, {local.strftime('%I:%M %p').lstrip('0')}",
            f"{self.pet_name} · {species}, {size} · {package}",
            f"Quoted: TSh {self.total_price:,.0f}",
            f"Customer: {self.partner_id.name or '-'} · {self.partner_id.phone or '-'}",
        ]
        if self.notes:
            lines.append(f"Notes: {self.notes[:200]}")
        if base_url:
            lines.append(f"Open in Odoo: {base_url.rstrip('/')}/odoo/grooming.appointment/{self.id}")
        lines.append("Please confirm the booking in Odoo.")
        return "\n".join(lines)

    @api.model
    def _cron_send_branch_alerts(self):
        if not self._branch_alerts_enabled():
            return
        pending = self.sudo().search([('branch_alert_state', '=', 'pending')], order='id', limit=20)
        if not pending:
            return
        cutoff = fields.Datetime.now() - timedelta(hours=self.BRANCH_ALERT_MAX_AGE_HOURS)
        stale = pending.filtered(lambda a: a.create_date and a.create_date < cutoff)
        if stale:
            stale.write({'branch_alert_state': 'failed'})
            for rec in stale:
                rec.message_post(body="Branch WhatsApp alert not sent: still queued after 24 hours.",
                                 subtype_xmlid='mail.mt_note')
        instance = self.env['whatsapp.instance'].sudo().get_default_instance()
        if not instance:
            _logger.warning("Grooming branch alerts: no active WhatsApp instance; %s alert(s) stay queued",
                            len(pending - stale))
            return
        for rec in pending - stale:
            number = rec._branch_alert_number()
            if not number:
                rec.write({'branch_alert_state': 'failed'})
                rec.message_post(body="Branch WhatsApp alert not sent: no number configured for this branch.",
                                 subtype_xmlid='mail.mt_note')
                continue
            ok, response = instance.send_message(number, rec._branch_alert_body())
            if ok:
                rec.write({'branch_alert_state': 'sent'})
                rec.message_post(body=f"Branch WhatsApp alert sent to {number}.", subtype_xmlid='mail.mt_note')
            else:
                # Stays queued; the next cron run retries until the 24-hour cutoff.
                _logger.warning("Grooming branch alert for %s failed: %s", rec.name, response)
            self.env.cr.commit()  # keep 'sent' even if a later message in this batch crashes

    @api.model
    def _cron_check_reminders(self):
        """Send reminders for appointments scheduled for tomorrow"""
        tomorrow = datetime.now().date() + timedelta(days=1)
        start_date = datetime.combine(tomorrow, datetime.min.time())
        end_date = datetime.combine(tomorrow, datetime.max.time())
        
        appointments = self.search([
            ('state', '=', 'confirmed'),
            ('appointment_date', '>=', start_date),
            ('appointment_date', '<=', end_date),
            ('reminder_sent', '=', False),
            ('partner_id.phone', '!=', False)
        ])
        
        # WhatsApp reminders disabled as per request
        for rec in appointments:
            rec.reminder_sent = True

    def action_cancel(self):
        self.write({'state': 'cancelled'})
    
    def action_reset(self):
        self.write({'state': 'pending'})
    
    def _compute_invoice_count(self):
        """Count related invoices from sale order"""
        for rec in self:
            if rec.sale_order_id:
                rec.invoice_count = len(rec.sale_order_id.invoice_ids)
            else:
                rec.invoice_count = 0
    
    def _ensure_pos_product(self, product):
        """Ensure product is available in POS"""
        if product and not product.available_in_pos:
            product.sudo().write({'available_in_pos': True})
        return product

    def action_view_customer(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Customer',
            'res_model': 'res.partner',
            'res_id': self.partner_id.id,
            'view_mode': 'form',
        }

    def action_view_pet(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Pet',
            'res_model': 'grooming.pet',
            'res_id': self.pet_id.id,
            'view_mode': 'form',
        }

    def action_create_payment(self):
        """Create Invoice and Open Payment Wizard"""
        self.ensure_one()
        if not self.sale_order_id:
             # Auto-create if missing (e.g. legacy appointments or error recovery)
             self.action_create_sale_order()
             
        # Create Invoice if needed
        if not self.sale_order_id.invoice_ids:
            # Check if order is confirmed
            if self.sale_order_id.state in ['draft', 'sent']:
                self.sale_order_id.action_confirm()
            self.sale_order_id._create_invoices()

        # Post Invoices (Auto-Validate)
        invoices = self.sale_order_id.invoice_ids
        for invoice in invoices:
            if invoice.state == 'draft':
                invoice.action_post()
            
        # Open Payment Wizard
        return {
            'name': 'Pay',
            'res_model': 'account.payment.register',
            'view_mode': 'form',
            'context': {
                'active_model': 'account.move',
                'active_ids': invoices.ids,
            },
            'target': 'new',
            'type': 'ir.actions.act_window',
        }

    def action_create_sale_order(self):
        """Create a Sales Order from the grooming appointment"""
        self.ensure_one()
        if self.sale_order_id:
            raise ValidationError("A Sales Order already exists for this appointment.")
        
        SaleOrder = self.env['sale.order']
        SaleOrderLine = self.env['sale.order.line']
        
        # Create the Sales Order
        order = SaleOrder.create({
            'partner_id': self.partner_id.id,
            'origin': self.name,
            'note': f"Grooming Appointment: {self.name}",
            'pet_id': self.pet_id.id,
        })
        
        # Add main service line
        if self.service_id and self.service_id.product_id:
            product = self._ensure_pos_product(self.service_id.product_id)
            price = self.service_id.get_price(self.pet_type, self.pet_category, with_grooming=True)
            SaleOrderLine.create({
                'order_id': order.id,
                'product_id': product.id,
                'name': f"{self.service_id.name} - {self.pet_name} ({self.pet_category})",
                'product_uom_qty': 1,
                'price_unit': price,
            })
        
        # Add addon lines
        for addon in self.addon_ids:
            if addon.product_id:
                product = self._ensure_pos_product(addon.product_id)
                price = addon.get_price(self.pet_type, self.pet_category, with_grooming=(self.service_type == 'full_grooming'))
                SaleOrderLine.create({
                    'order_id': order.id,
                    'product_id': product.id,
                    'name': f"{addon.name} - {self.pet_name}",
                    'product_uom_qty': 1,
                    'price_unit': price,
                })
        
        # Add extra charges as service lines
        # Fetch products (prefer specific, fallback to misc)
        misc_product = self.env.ref('grooming.product_grooming_misc', raise_if_not_found=False)
        detangling_product = self.env.ref('grooming.product_grooming_detangling', raise_if_not_found=False) or misc_product
        handling_product = self.env.ref('grooming.product_grooming_handling', raise_if_not_found=False) or misc_product
        
        # Ensure they are POS ready
        if misc_product: self._ensure_pos_product(misc_product)
        if detangling_product: self._ensure_pos_product(detangling_product)
        if handling_product: self._ensure_pos_product(handling_product)

        config = self.env['ir.config_parameter'].sudo()
        detangling_fee = config.get_float('grooming.detangling_fee', default=100000.0)
        handling_fee = config.get_float('grooming.handling_fee', default=20000.0)
        late_pickup_fee = config.get_float('grooming.late_pickup_fee', default=20000.0)

        if self.has_detangling:
            SaleOrderLine.create({
                'order_id': order.id,
                'product_id': detangling_product.id if detangling_product else False,
                'name': f"Detangling Fee - {self.pet_name}",
                'product_uom_qty': 1,
                'price_unit': detangling_fee,
            })
        
        if self.has_handling:
            SaleOrderLine.create({
                'order_id': order.id,
                'product_id': handling_product.id if handling_product else False,
                'name': f"Handling Fee - {self.pet_name}",
                'product_uom_qty': 1,
                'price_unit': handling_fee,
            })
        
        if self.late_pickup_hours > 0:
            SaleOrderLine.create({
                'order_id': order.id,
                'product_id': misc_product.id if misc_product else False,
                'name': f"Late Pickup Fee ({self.late_pickup_hours} hrs) - {self.pet_name}",
                'product_uom_qty': 1,
                'price_unit': self.late_pickup_hours * late_pickup_fee,
            })
        
        self.sale_order_id = order.id
        
        return {
            'type': 'ir.actions.act_window',
            'name': 'Sales Order',
            'res_model': 'sale.order',
            'res_id': order.id,
            'view_mode': 'form',
            'target': 'current',
        }
    
    def action_view_sale_order(self):
        """Open the related Sales Order"""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Sales Order',
            'res_model': 'sale.order',
            'res_id': self.sale_order_id.id,
            'view_mode': 'form',
            'target': 'current',
        }
    
    def action_view_invoices(self):
        """Open related invoices"""
        self.ensure_one()
        if self.sale_order_id:
            return {
                'type': 'ir.actions.act_window',
                'name': 'Invoices',
                'res_model': 'account.move',
                'domain': [('id', 'in', self.sale_order_id.invoice_ids.ids)],
                'view_mode': 'list,form',
                'views': [[False, 'list'], [False, 'form']],
                'target': 'current',
                'context': {'create': False},
            }
    
    def action_create_pos_order(self):
        """Create a POS Order from the grooming appointment"""
        self.ensure_one()
        if self.pos_order_id:
            raise ValidationError("A POS Order already exists for this appointment.")
        
        # Find an active POS session
        PosSession = self.env['pos.session']
        session = PosSession.search([('state', '=', 'opened')], limit=1)
        
        if not session:
            raise ValidationError("No active POS session found. Please open a POS session first.")
        
        PosOrder = self.env['pos.order']
        PosOrderLine = self.env['pos.order.line']
        
        # Create the POS Order (no taxes charged)
        pos_order = PosOrder.create({
            'partner_id': self.partner_id.id,
            'session_id': session.id,
            'pricelist_id': session.config_id.pricelist_id.id,
            'amount_tax': 0,
            'amount_total': 0,
            'amount_paid': 0,
            'amount_return': 0,
            'pet_id': self.pet_id.id,
        })
        
        # Add main service line
        if self.service_id and self.service_id.product_id:
            price = self.service_id.sudo().get_price(self.pet_type, self.pet_category, with_grooming=True)
            PosOrderLine.create({
                'order_id': pos_order.id,
                'product_id': self.service_id.product_id.id,
                'full_product_name': f"{self.service_id.name} - {self.pet_name}",
                'qty': 1,
                'price_unit': price,
                'price_subtotal': price,
                'price_subtotal_incl': price,
            })
        
        # Add addon lines
        for addon in self.addon_ids:
            if addon.product_id:
                price = addon.sudo().get_price(self.pet_type, self.pet_category, with_grooming=(self.service_type == 'full_grooming'))
                PosOrderLine.create({
                    'order_id': pos_order.id,
                    'product_id': addon.product_id.id,
                    'full_product_name': f"{addon.name} - {self.pet_name}",
                    'qty': 1,
                    'price_unit': price,
                    'price_subtotal': price,
                    'price_subtotal_incl': price,
                })
        
        # Add extra charges
        misc_product = self.env.ref('grooming.product_grooming_misc', raise_if_not_found=False)
        
        config = self.env['ir.config_parameter'].sudo()
        detangling_fee = config.get_float('grooming.detangling_fee', default=100000.0)
        handling_fee = config.get_float('grooming.handling_fee', default=20000.0)
        late_pickup_fee = config.get_float('grooming.late_pickup_fee', default=20000.0)
        
        if self.has_detangling and misc_product:
            PosOrderLine.create({
                'order_id': pos_order.id,
                'product_id': misc_product.id,
                'full_product_name': f"Detangling Fee - {self.pet_name}",
                'qty': 1,
                'price_unit': detangling_fee,
                'price_subtotal': detangling_fee,
                'price_subtotal_incl': detangling_fee,
            })
        
        if self.has_handling and misc_product:
            PosOrderLine.create({
                'order_id': pos_order.id,
                'product_id': misc_product.id,
                'full_product_name': f"Handling Fee - {self.pet_name}",
                'qty': 1,
                'price_unit': handling_fee,
                'price_subtotal': handling_fee,
                'price_subtotal_incl': handling_fee,
            })
        
        if self.late_pickup_hours > 0 and misc_product:
            late_fee = self.late_pickup_hours * late_pickup_fee
            PosOrderLine.create({
                'order_id': pos_order.id,
                'product_id': misc_product.id,
                'full_product_name': f"Late Pickup Fee ({self.late_pickup_hours} hrs) - {self.pet_name}",
                'qty': 1,
                'price_unit': late_fee,
                'price_subtotal': late_fee,
                'price_subtotal_incl': late_fee,
            })
        
        self.pos_order_id = pos_order.id
        
        return {
            'type': 'ir.actions.act_window',
            'name': 'POS Order',
            'res_model': 'pos.order',
            'res_id': pos_order.id,
            'view_mode': 'form',
            'target': 'current',
        }
    
    def action_view_pos_order(self):
        """Open the related POS Order"""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'POS Order',
            'res_model': 'pos.order',
            'res_id': self.pos_order_id.id,
            'view_mode': 'form',
            'target': 'current',
        }

    @api.model
    def get_main_dashboard_stats(self):
        """Fetch statistics for the main dashboard"""
        uid = self.env.uid
        
        # Counts by state
        pending = self.search_count([('state', '=', 'pending')])
        confirmed = self.search_count([('state', '=', 'confirmed')])
        in_progress = self.search_count([('state', '=', 'in_progress')])
        completed = self.search_count([('state', '=', 'completed')])
        
        # Revenue (Completed appointments this month)
        start_of_month = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        revenue_domain = [
            ('state', '=', 'completed'),
            ('appointment_date', '>=', start_of_month)
        ]
        revenue_recs = self.search(revenue_domain)
        total_revenue = sum(revenue_recs.mapped('total_price'))
        
        # Expenses (Posted this month)
        Expense = self.env['grooming.expense']
        expense_domain = [
            ('state', '=', 'posted'),
            ('date', '>=', start_of_month.date())
        ]
        total_expenses = sum(Expense.search(expense_domain).mapped('amount'))
        pending_expenses = Expense.search_count([('state', '=', 'draft')])
        
        # Recent Appointments (Limit 5)
        recent_appointments = self.search_read(
            [], 
            ['name', 'pet_name', 'partner_id', 'appointment_date', 'state', 'total_price'], 
            order='appointment_date desc', 
            limit=5
        )
        
        return {
            'total_appointments': pending + confirmed + in_progress + completed,
            'pending': pending,
            'confirmed': confirmed,
            'in_progress': in_progress,
            'completed': completed,
            'total_revenue_month': total_revenue,
            'total_expenses_month': total_expenses,
            'pending_expenses': pending_expenses,
            'recent_appointments': recent_appointments,
        }

