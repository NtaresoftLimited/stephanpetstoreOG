# -*- coding: utf-8 -*-
"""
Grooming Controllers
Handles web routes for grooming page, booking, and Selcom payment gateway.
"""

from odoo import http
from odoo.http import request
from datetime import datetime, timedelta
import json
import logging

_logger = logging.getLogger(__name__)


class GroomingController(http.Controller):
    """Web controller for grooming pages and Selcom gateway"""
    
    @http.route('/grooming', type='http', auth='public', website=True)
    def grooming_page(self, **kwargs):
        """Render the grooming booking page"""
        packages = request.env['grooming.service'].sudo().search([
            ('active', '=', True),
            ('is_addon', '=', False)
        ], order='sequence')
        
        addons = request.env['grooming.service'].sudo().search([
            ('active', '=', True),
            ('is_addon', '=', True)
        ], order='sequence')
        
        pricing_data = []
        for pkg in packages:
            for line in pkg.price_line_ids:
                pricing_data.append({
                    'package_id': pkg.id,
                    'package_name': pkg.name,
                    'species': line.species,
                    'category': line.size_category,
                    'price': line.price
                })
        
        time_slots = []
        cursor = datetime.strptime('09:00', '%H:%M')
        end = datetime.strptime('20:00', '%H:%M')
        while cursor <= end:
            time_slots.append((cursor.strftime('%H:%M'), cursor.strftime('%-I:%M %p')))
            cursor += timedelta(minutes=30)
        
        min_date = datetime.now().strftime('%Y-%m-%d')
        
        return request.render('grooming.grooming_page', {
            'packages': packages,
            'addons': addons,
            'pricing_json': json.dumps(pricing_data),
            'time_slots': time_slots,
            'min_date': min_date,
        })
    
    @http.route('/grooming/book', type='http', auth='public', website=True, methods=['POST'], csrf=True)
    def book_appointment(self, **post):
        """Handle booking form submission"""
        try:
            required_fields = ['customer_name', 'customer_phone', 'pet_name', 'pet_type', 
                             'pet_category', 'service_id', 'preferred_date', 'preferred_time']
            for field in required_fields:
                if not post.get(field):
                    return request.render('grooming.booking_error', {
                        'error': f'Missing required field: {field.replace("_", " ").title()}'
                    })
            
            phone = post.get('customer_phone', '')
            if len(phone) < 9: 
                 return request.render('grooming.booking_error', {
                    'error': 'Please enter a valid phone number'
                })
            
            Partner = request.env['res.partner'].sudo()
            partner_domain = [('phone', '=', phone)]
            if 'mobile' in Partner._fields:
                partner_domain = ['|', ('phone', '=', phone), ('mobile', '=', phone)]
            partner = Partner.search(partner_domain, limit=1)
            
            if not partner:
                partner = Partner.create({
                    'name': post.get('customer_name'),
                    'phone': phone,
                    'email': post.get('customer_email') or False,
                })
            
            date_str = post.get('preferred_date')
            time_str = post.get('preferred_time')
            
            time_24h = datetime.strptime(time_str, '%H:%M').strftime('%H:%M')
            appointment_dt = datetime.strptime(f'{date_str} {time_24h}', '%Y-%m-%d %H:%M')
            
            if appointment_dt.weekday() == 6:
                return request.render('grooming.booking_error', {
                    'error': 'We are closed on Sundays. Please choose another day.'
                })
            
            addon_ids = []
            for key in post:
                if key.startswith('addon_') and post.get(key) == 'on':
                    addon_id = int(key.replace('addon_', ''))
                    addon_ids.append(addon_id)

            has_detangling = post.get('has_detangling') == 'on'
            has_handling = post.get('has_handling') == 'on'
            branch = post.get('branch') if post.get('branch') in ('masaki', 'mikocheni') else 'masaki'
            
            Appointment = request.env['grooming.appointment'].sudo()
            appointment_values = {
                'partner_id': partner.id,
                'pet_name': post.get('pet_name'),
                'pet_type': post.get('pet_type'),
                'pet_category': post.get('pet_category'),
                'service_type': 'full_grooming',
                'service_id': int(post.get('service_id')),
                'addon_ids': [(6, 0, addon_ids)],
                'has_detangling': has_detangling,
                'has_handling': has_handling,
                'appointment_date': appointment_dt,
                'preferred_time': time_str,
                'branch': branch,
                'notes': post.get('notes'),
                'state': 'pending',
                'booking_source': 'website_odoo',
            }
            if 'website_id' in Appointment._fields:
                appointment_values['website_id'] = request.website.id
            appointment = Appointment.create(appointment_values)
            
            return request.render('grooming.booking_success', {
                'appointment': appointment,
            })
            
        except Exception as e:
            return request.render('grooming.booking_error', {
                'error': str(e)
            })
    
    @http.route('/grooming/track', type='http', auth='public', website=True)
    def track_appointment(self, **kwargs):
        """Track appointment status"""
        phone = kwargs.get('phone', '')
        appointments = []
        
        if phone:
            Partner = request.env['res.partner'].sudo()
            partner_domain = [('phone', '=', phone)]
            if 'mobile' in Partner._fields:
                partner_domain = ['|', ('phone', '=', phone), ('mobile', '=', phone)]
            partner = Partner.search(partner_domain, limit=1)
            
            if partner:
                appointments = request.env['grooming.appointment'].sudo().search([
                    ('partner_id', '=', partner.id)
                ], order='appointment_date desc', limit=10)
        
        return request.render('grooming.track_page', {
            'phone': phone,
            'appointments': appointments,
        })

    # =========================================================================
    # SELCOM PAYMENT GATEWAY & API ROUTES (WEBSITE INTEGRATION)
    # =========================================================================

    @http.route('/api/v1/grooming/selcom/webhook', type='jsonrpc', methods=['POST'], auth='public', csrf=False)
    def selcom_grooming_webhook(self, **kwargs):
        """Receive Selcom payment notifications for online grooming bookings"""
        try:
            payload = request.httprequest.get_json(silent=True) or {}
            _logger.info("[Grooming Selcom Webhook] Received payload: %s", payload)

            order_id = payload.get('order_id') or payload.get('reference') or payload.get('remarks')
            trans_id = payload.get('transid') or payload.get('transaction_id')
            status = payload.get('result') or payload.get('payment_status')
            amount = float(payload.get('amount') or 0.0)

            if not order_id:
                return {'result': 'FAIL', 'message': 'Missing order_id'}

            Appointment = request.env['grooming.appointment'].sudo()
            appt = Appointment.search([
                '|', ('name', '=', order_id), ('selcom_order_id', '=', order_id)
            ], limit=1)

            if not appt:
                _logger.warning("[Grooming Selcom Webhook] Appointment not found for order_id: %s", order_id)
                return {'result': 'FAIL', 'message': 'Appointment not found'}

            if str(status).upper() in ('SUCCESS', 'COMPLETED', 'PAID'):
                appt.action_selcom_payment_success(trans_id=trans_id, amount=amount, raw_response=payload)
                return {'result': 'SUCCESS', 'message': 'Payment acknowledged'}
            else:
                appt.write({
                    'online_payment_status': 'failed',
                    'selcom_trans_id': trans_id or appt.selcom_trans_id
                })
                appt.message_post(body=f"⚠️ Selcom payment notification received with status: {status}")
                return {'result': 'FAIL', 'message': f'Payment status: {status}'}

        except Exception as e:
            _logger.exception("[Grooming Selcom Webhook] Error: %s", e)
            return {'result': 'ERROR', 'message': str(e)}

    @http.route('/api/v1/grooming/selcom/initiate', type='jsonrpc', methods=['POST'], auth='public', csrf=False)
    def selcom_grooming_initiate(self, appointment_id=None, booking_ref=None, msisdn=None, amount=None, **kwargs):
        """Initiate Selcom checkout for an online grooming appointment"""
        try:
            Appointment = request.env['grooming.appointment'].sudo()
            appt = None
            if appointment_id:
                appt = Appointment.browse(int(appointment_id))
            elif booking_ref:
                appt = Appointment.search([
                    '|', ('name', '=', booking_ref), ('notes', 'ilike', booking_ref)
                ], limit=1)

            if not appt or not appt.exists():
                return {'success': False, 'error': 'Appointment not found'}

            res = appt.action_initiate_selcom_payment(msisdn=msisdn, amount=amount)
            return res
        except Exception as e:
            _logger.exception("[Grooming Selcom Initiate] Error: %s", e)
            return {'success': False, 'error': str(e)}
