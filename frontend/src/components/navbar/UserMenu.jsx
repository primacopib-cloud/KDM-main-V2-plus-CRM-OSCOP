import React from 'react';
import { Link } from 'react-router-dom';
import {
  User, LogOut, Settings, Shield, LayoutDashboard, ShoppingCart, Package,
  FileText, Wallet, Users, BarChart3, Store, Building2, ChevronDown, Bell,
  FileSignature, MapPin, CreditCard, Home, Heart, Truck, HeartHandshake, Server, ExternalLink,
} from 'lucide-react';
import { API } from '../../services/http';

const roleBadge = (user, t) => {
  if (user?.is_admin || ['admin', 'ADMIN', 'SUPER_ADMIN'].includes(user?.role))
    return ['Admin', 'bg-[#D9B35A]/20 text-[#E9CF8E] border-[#D9B35A]/40'];
  const map = {
    vendor: [t('roles.vendor_pro'), 'bg-emerald-500/15 text-emerald-300 border-emerald-400/30'],
    COOPER: ["COOPER'S", 'bg-sky-500/15 text-sky-300 border-sky-400/30'],
    GERANT_LOLO_POINT: ['Gérant LOLODRIVE', 'bg-orange-500/15 text-orange-300 border-orange-400/30'],
    OPERATEUR_POS: ['Opérateur POS', 'bg-rose-500/15 text-rose-300 border-rose-400/30'],
    TITULAIRE_PASS: ['PASS', 'bg-teal-500/15 text-teal-300 border-teal-400/30'],
  };
  return map[user?.role] || [t('roles.buyer_pro'), 'bg-[#8B5CF6]/20 text-[#CDB4F0] border-[#8B5CF6]/40'];
};

export const UserMenu = ({ user, nav, showUserMenu, setShowUserMenu, handleLogout, unreadCount, t }) => (
                <div className="relative">
                  <button 
                    onClick={() => setShowUserMenu(!showUserMenu)}
                    className="flex items-center gap-2 px-3 py-2 rounded-xl hover:bg-white/[0.06] transition-colors"
                  >
                    <div className="w-7 h-7 rounded-full bg-gradient-to-br from-[#D9B35A] to-[#D4AF37] flex items-center justify-center">
                      <User className="w-3.5 h-3.5 text-black" />
                    </div>
                    <span className="text-sm text-white/90 hidden md:block max-w-[120px] truncate">
                      {user?.contact_name || user?.email?.split('@')[0] || t('nav.my_account')}
                    </span>
                    <ChevronDown className="w-3.5 h-3.5 text-white/50" />
                  </button>

                  {showUserMenu && (
                    <div 
                      className="absolute right-0 mt-2 w-64 rounded-xl overflow-hidden shadow-xl z-50"
                      style={{
                        background: '#2B1548',
                        border: '1px solid rgba(212,175,55,0.45)',
                        boxShadow: '0 18px 48px rgba(0,0,0,0.45), 0 4px 12px rgba(212,175,55,0.10)',
                        backdropFilter: 'blur(20px)'
                      }}
                    >
                      <div className="max-h-[78vh] overflow-y-auto">
                      <div className="p-3 border-b border-[#D9B35A]/25" style={{ background: 'linear-gradient(135deg, rgba(212,175,55,0.14), rgba(212,175,55,0.04))' }}>
                        <div className="flex items-center gap-2">
                          <p className="text-sm font-semibold text-white">{user?.contact_name || 'Utilisateur'}</p>
                          {(() => { const [label, cls] = roleBadge(user, t); return (
                            <span data-testid="user-menu-role-badge"
                              className={`px-2 py-0.5 rounded-full text-[9px] font-bold uppercase tracking-wide border ${cls}`}>
                              {label}
                            </span>
                          ); })()}
                        </div>
                        <p className="text-xs text-white/50 truncate">{user?.email}</p>
                        {user?.company_name && (
                          <p className="text-xs text-[#D9B35A] mt-1 font-medium">{user.company_name}</p>
                        )}
                      </div>
                      {/* Buyer/member section */}
                      <div className="p-2">
                        {nav.dropdown.buyer.map((item) => {
                          const Icon = item.icon;
                          return (
                            <Link
                              key={item.href}
                              to={item.href}
                              className="flex items-center gap-2 px-3 py-2 text-sm text-white/80 hover:bg-white/[0.06] rounded-lg"
                              onClick={() => setShowUserMenu(false)}
                              data-testid={`user-menu-${item.href.replace(/\//g, '-')}`}
                            >
                              <Icon className="w-4 h-4" />
                              {item.label.includes('.') ? t(item.label) : item.label}
                              {item.href === '/wallet' && (
                                <span className="ml-auto text-xs text-[#D9B35A]">{user?.credits || 0} cr</span>
                              )}
                            </Link>
                          );
                        })}
                        <a
                          href={`${API}/sso/to-cmc`}
                          className="flex items-center gap-2 px-3 py-2 text-sm text-white/80 hover:bg-white/[0.06] rounded-lg"
                          onClick={() => setShowUserMenu(false)}
                          data-testid="user-menu-cmc-link"
                        >
                          <ExternalLink className="w-4 h-4" />
                          Ouvrir la CMC
                          <span className="ml-auto text-[9px] text-white/35 uppercase">sans reconnexion</span>
                        </a>
                        <Link
                          to="/notifications"
                          className="flex items-center gap-2 px-3 py-2 text-sm text-white/80 hover:bg-white/[0.06] rounded-lg"
                          onClick={() => setShowUserMenu(false)}
                          data-testid="user-menu-notifications"
                        >
                          <Bell className="w-4 h-4" />
                          {t('nav.notifications')}
                          {unreadCount > 0 && (
                            <span className="ml-auto text-xs bg-red-500 text-white rounded-full px-1.5">{unreadCount}</span>
                          )}
                        </Link>
                      </div>

                      {/* Vendor section */}
                      {nav.dropdown.vendor.length > 0 && (
                        <div className="p-2 border-t border-white/10">
                          <p className="text-[10px] uppercase tracking-wider text-white/40 px-3 pt-1 pb-1.5 font-semibold">Vendeur</p>
                          {nav.dropdown.vendor.map((item) => {
                            const Icon = item.icon;
                            return (
                              <Link
                                key={item.href}
                                to={item.href}
                                className="flex items-center gap-2 px-3 py-2 text-sm text-white/80 hover:bg-white/[0.06] rounded-lg"
                                onClick={() => setShowUserMenu(false)}
                              >
                                <Icon className="w-4 h-4" />
                                {item.label.includes('.') ? t(item.label) : item.label}
                              </Link>
                            );
                          })}
                        </div>
                      )}

                      {/* Admin section */}
                      {nav.dropdown.admin.length > 0 && (
                        <div className="p-2 border-t border-white/10">
                          <p className="text-[10px] uppercase tracking-wider text-[#D9B35A]/70 px-3 pt-1 pb-1.5 font-semibold flex items-center gap-1">
                            <Shield className="w-3 h-3" /> Administration
                          </p>
                          {nav.dropdown.admin.map((item) => {
                            const Icon = item.icon;
                            return (
                              <Link
                                key={item.href}
                                to={item.href}
                                className="flex items-center gap-2 px-3 py-2 text-sm text-[#D9B35A] hover:bg-[#D9B35A]/10 rounded-lg"
                                onClick={() => setShowUserMenu(false)}
                                data-testid={`admin-menu-${item.href.replace(/\//g, '-')}`}
                              >
                                <Icon className="w-4 h-4" />
                                {item.label.includes('.') ? t(item.label) : item.label}
                              </Link>
                            );
                          })}
                        </div>
                      )}

                      <div className="p-2 border-t border-white/10">
                        <button
                          onClick={() => {
                            setShowUserMenu(false);
                            handleLogout();
                          }}
                          className="flex items-center gap-2 px-3 py-2 text-sm text-red-400 hover:bg-red-500/10 rounded-lg w-full"
                          data-testid="user-menu-logout"
                        >
                          <LogOut className="w-4 h-4" />
                          {t('nav.logout')}
                        </button>
                      </div>
                      </div>
                    </div>
                  )}
                </div>
);
