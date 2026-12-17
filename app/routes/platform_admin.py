"""
Platform Admin Dashboard - For managing the entire SaaS platform.
Only accessible by users with is_platform_admin=True.
"""
from datetime import datetime, timedelta, date
from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from app.models import (
    db, Organization, User, Farm,
    Animal, StaffMembership, UserInvitation
)
from app.decorators import platform_admin_required
from sqlalchemy import func, desc

platform_admin_bp = Blueprint('platform_admin', __name__)


@platform_admin_bp.route('/dashboard')
@login_required
@platform_admin_required
def dashboard():
    """Main platform admin dashboard with key metrics."""
    
    # Organization metrics
    total_organizations = Organization.query.count()
    active_organizations = Organization.query.filter_by(is_active=True).count()
    
    # User metrics
    total_users = User.query.filter_by(is_platform_admin=False).count()
    active_users = User.query.filter_by(is_active=True, is_platform_admin=False).count()
    organization_owners = User.query.filter_by(is_organization_owner=True).count()
    
    # Farm metrics
    total_farms = Farm.query.count()
    active_farms = Farm.query.filter_by(status='ACTIVE').count()
    
    # Animal metrics
    total_animals = Animal.query.filter(
        Animal.status.in_(['ACTIVE', 'PREGNANT', 'SICK', 'QUARANTINE'])
    ).count()
    
    # Recent signups (last 30 days)
    thirty_days_ago = datetime.utcnow() - timedelta(days=30)
    recent_signups = Organization.query.filter(
        Organization.created_at >= thirty_days_ago
    ).count()
    
    # Recent organizations
    recent_orgs = Organization.query.order_by(
        Organization.created_at.desc()
    ).limit(10).all()
    
    stats = {
        'total_organizations': total_organizations,
        'active_organizations': active_organizations,
        'total_users': total_users,
        'active_users': active_users,
        'organization_owners': organization_owners,
        'total_farms': total_farms,
        'active_farms': active_farms,
        'total_animals': total_animals,
        'recent_signups': recent_signups,
        'new_orgs_this_month': recent_signups,
        'new_users_this_month': User.query.filter(
            User.date_joined >= thirty_days_ago,
            User.is_platform_admin == False
        ).count(),
    }

    return render_template('platform_admin/dashboard.html',
                         stats=stats,
                         recent_organizations=recent_orgs,
                         alerts=[])


@platform_admin_bp.route('/organizations')
@login_required
@platform_admin_required
def organizations():
    """List all organizations with filtering."""
    page = request.args.get('page', 1, type=int)
    status_filter = request.args.get('status', 'all')
    search = request.args.get('search', '')
    
    query = Organization.query
    
    # Apply filters
    if status_filter == 'active':
        query = query.filter_by(is_active=True)
    elif status_filter == 'inactive':
        query = query.filter_by(is_active=False)
    
    if search:
        query = query.filter(
            db.or_(
                Organization.name.ilike(f'%{search}%'),
                Organization.slug.ilike(f'%{search}%'),
                Organization.business_email.ilike(f'%{search}%')
            )
        )
    
    # Paginate
    per_page = 20
    pagination = query.order_by(Organization.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )

    return render_template('platform_admin/organizations.html',
                         organizations=pagination.items,
                         pagination=pagination,
                         status_filter=status_filter,
                         search=search)


@platform_admin_bp.route('/organizations/<int:org_id>')
@login_required
@platform_admin_required
def organization_detail(org_id):
    """View detailed information about an organization."""
    org = Organization.query.get_or_404(org_id)
    
    # Get organization statistics
    farms = Farm.query.filter_by(organization_id=org.id).all()
    users = User.query.filter_by(organization_id=org.id).all()
    
    total_animals = db.session.query(func.count(Animal.id)).join(Farm).filter(
        Farm.organization_id == org.id,
        Animal.status.in_(['ACTIVE', 'PREGNANT', 'SICK', 'QUARANTINE'])
    ).scalar() or 0
    
    total_staff = db.session.query(func.count(func.distinct(StaffMembership.user_id))).join(Farm).filter(
        Farm.organization_id == org.id,
        StaffMembership.is_active == True
    ).scalar() or 0
    
    # Usage summary
    usage = {
        'farms': len([f for f in farms if f.status == 'ACTIVE']),
        'animals': total_animals,
        'staff': total_staff,
    }
    
    return render_template('platform_admin/organization_detail.html',
                         organization=org,
                         farms=farms,
                         users=users,
                         usage=usage)


@platform_admin_bp.route('/organizations/<int:org_id>/suspend', methods=['POST'])
@login_required
@platform_admin_required
def suspend_organization(org_id):
    """Suspend an organization (make inactive)."""
    org = Organization.query.get_or_404(org_id)
    org.is_active = False
    org.updated_at = datetime.utcnow()
    
    db.session.commit()
    
    flash(f'Organization "{org.name}" has been suspended.', 'success')
    return redirect(url_for('platform_admin.organization_detail', org_id=org.id))


@platform_admin_bp.route('/organizations/<int:org_id>/activate', methods=['POST'])
@login_required
@platform_admin_required
def activate_organization(org_id):
    """Reactivate a suspended organization."""
    org = Organization.query.get_or_404(org_id)
    org.is_active = True
    org.updated_at = datetime.utcnow()
    
    db.session.commit()
    
    flash(f'Organization "{org.name}" has been activated.', 'success')
    return redirect(url_for('platform_admin.organization_detail', org_id=org.id))


@platform_admin_bp.route('/users')
@login_required
@platform_admin_required
def users():
    """List all users with filtering."""
    page = request.args.get('page', 1, type=int)
    search = request.args.get('search', '')
    
    query = User.query.filter_by(is_platform_admin=False)
    
    if search:
        query = query.filter(
            db.or_(
                User.username.ilike(f'%{search}%'),
                User.email.ilike(f'%{search}%'),
                User.first_name.ilike(f'%{search}%'),
                User.last_name.ilike(f'%{search}%')
            )
        )
    
    # Paginate
    per_page = 50
    pagination = query.order_by(User.date_joined.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )

    week_ago = datetime.utcnow() - timedelta(days=7)
    stats = {
        'total_users': User.query.filter_by(is_platform_admin=False).count(),
        'active_users': User.query.filter_by(is_active=True, is_platform_admin=False).count(),
        'org_owners': User.query.filter_by(is_organization_owner=True).count(),
        'new_this_week': User.query.filter(
            User.date_joined >= week_ago,
            User.is_platform_admin == False,
        ).count(),
    }

    return render_template('platform_admin/users.html',
                         users=pagination.items,
                         pagination=pagination,
                         stats=stats,
                         search=search)


@platform_admin_bp.route('/analytics')
@login_required
@platform_admin_required
def analytics():
    """Platform analytics and reporting."""
    thirty_days_ago = datetime.utcnow() - timedelta(days=30)

    # Signup trend (last 12 months) — labels + data for Chart.js
    user_labels, user_data = [], []
    for i in range(11, -1, -1):
        month_start = (datetime.utcnow() - timedelta(days=30 * i)).replace(
            day=1, hour=0, minute=0, second=0, microsecond=0)
        month_end = (datetime.utcnow() - timedelta(days=30 * (i - 1))).replace(
            day=1, hour=0, minute=0, second=0, microsecond=0) if i > 0 else datetime.utcnow()
        label = month_start.strftime('%b %Y')
        user_labels.append(label)
        user_data.append(
            User.query.filter(
                User.date_joined >= month_start,
                User.date_joined < month_end,
                User.is_platform_admin == False
            ).count()
        )

    total_orgs = Organization.query.count()
    new_orgs = Organization.query.filter(Organization.created_at >= thirty_days_ago).count()
    active_users = User.query.filter_by(is_active=True, is_platform_admin=False).count()

    metrics = {
        'total_organizations': total_orgs,
        'new_organizations': new_orgs,
        'org_growth': 0,
        'active_users': active_users,
        'user_growth': 0,
        'total_farms': Farm.query.count(),
        'total_animals': Animal.query.filter(
            Animal.status.in_(['ACTIVE', 'PREGNANT', 'SICK', 'QUARANTINE'])
        ).count(),
    }

    funnel = {
        'signups': total_orgs,
        'activated': Organization.query.filter(Organization.setup_completed == True).count(),
        'active': Organization.query.filter_by(is_active=True).count(),
    }

    chart_data = {
        'user_labels': user_labels,
        'user_data': user_data,
    }

    # Top orgs by animal count
    top_orgs_query = db.session.query(
        Organization,
        func.count(Animal.id).label('animal_count'),
        func.count(func.distinct(User.id)).label('user_count'),
    ).outerjoin(Farm, Farm.organization_id == Organization.id
    ).outerjoin(Animal, Animal.farm_id == Farm.id
    ).outerjoin(User, User.organization_id == Organization.id
    ).group_by(Organization.id).order_by(desc('animal_count')).limit(10).all()

    top_organizations = [
        {'id': org.id, 'name': org.name,
         'status': 'Active' if org.is_active else 'Inactive',
         'animal_count': ac, 'user_count': uc}
        for org, ac, uc in top_orgs_query
    ]

    inactive_organizations = Organization.query.filter_by(is_active=False).limit(10).all()

    return render_template('platform_admin/analytics.html',
                         metrics=metrics,
                         funnel=funnel,
                         chart_data=chart_data,
                         top_organizations=top_organizations,
                         inactive_organizations=inactive_organizations)


@platform_admin_bp.route('/system-health')
@login_required
@platform_admin_required
def system_health():
    """System health monitoring."""
    import time

    # Quick DB connectivity check
    t0 = time.time()
    db_ok = False
    try:
        db.session.execute(db.text('SELECT 1'))
        db_ok = True
    except Exception:
        pass
    db_response_ms = round((time.time() - t0) * 1000)

    db_health = {'status': 'healthy' if db_ok else 'error', 'response_time': db_response_ms}
    supabase_health = {'status': 'unknown', 'response_time': 0}
    redis_health = {'status': 'unknown', 'memory_usage': 0}
    celery_health = {'status': 'unknown', 'active_workers': 0}

    system_status = {
        'overall': 'healthy' if db_ok else 'degraded',
        'last_check': datetime.utcnow(),
        'uptime_days': 0,
        'uptime_percentage': 99.9,
    }

    neon_metrics = {
        'size_gb': 0,
        'usage_percentage': 0,
        'active_connections': 0,
        'max_connections': 100,
        'queries_per_second': 0,
        'avg_query_time': db_response_ms,
        'top_tables': [
            {'name': 'animals', 'size': str(Animal.query.count()) + ' rows'},
            {'name': 'organizations', 'size': str(Organization.query.count()) + ' rows'},
            {'name': 'users', 'size': str(User.query.count()) + ' rows'},
            {'name': 'farms', 'size': str(Farm.query.count()) + ' rows'},
        ]
    }

    supabase_metrics = {
        'size_gb': 0,
        'usage_percentage': 0,
        'archived_records': 0,
        'last_archival': None,
        'compression_ratio': 0,
        'oldest_record': 'N/A',
        'orgs_with_archives': 0,
    }

    performance = {
        'avg_response_time': db_response_ms,
        'requests_per_minute': 0,
        'error_rate': 0,
        'active_sessions': 0,
    }

    celery_stats = {'pending': 0, 'running': 0, 'completed': 0, 'failed': 0}
    recent_jobs = []
    system_alerts = []

    # Real counts
    table_stats = {
        'organizations': Organization.query.count(),
        'users': User.query.count(),
        'farms': Farm.query.count(),
        'animals': Animal.query.count(),
        'invitations': UserInvitation.query.count(),
    }

    return render_template('platform_admin/system_health.html',
                         system_status=system_status,
                         db_health=db_health,
                         supabase_health=supabase_health,
                         redis_health=redis_health,
                         celery_health=celery_health,
                         neon_metrics=neon_metrics,
                         supabase_metrics=supabase_metrics,
                         performance=performance,
                         celery_stats=celery_stats,
                         recent_jobs=recent_jobs,
                         system_alerts=system_alerts,
                         table_stats=table_stats)
