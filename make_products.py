import os
import xml.etree.ElementTree as ET

products = {
    'mancozeb': {
        'title': 'Mancozeb 75% WP',
        'sub': 'Contact Fungicide (Indofil M-45)',
        'color': '#dc2626',
        'bg': '#fef2f2',
        'icon': '🛡️',
        'badge': 'ANTIFUNGAL',
        'badge_bg': '#fee2e2',
        'desc': 'Protective Contact Spray'
    },
    'copper_oxychloride': {
        'title': 'Copper Oxychloride 50%',
        'sub': 'Broad Bactericide / Blitox',
        'color': '#0284c7',
        'bg': '#f0f9ff',
        'icon': '🧪',
        'badge': 'BACTERICIDE',
        'badge_bg': '#e0f2fe',
        'desc': 'Blue Copper Protection'
    },
    'neem_oil': {
        'title': 'Cold-Pressed Neem Oil',
        'sub': '10,000 PPM Azadirachtin',
        'color': '#16a34a',
        'bg': '#f0fdf4',
        'icon': '🌿',
        'badge': '100% ORGANIC',
        'badge_bg': '#dcfce7',
        'desc': 'Bio-Pest and Mite Repellent'
    },
    'trichoderma': {
        'title': 'Trichoderma Viride',
        'sub': 'Bio-Control Antagonistic Fungi',
        'color': '#059669',
        'bg': '#ecfdf5',
        'icon': '🔬',
        'badge': 'BIO-FUNGICIDE',
        'badge_bg': '#d1fae5',
        'desc': 'Soil and Root Defender'
    },
    'npk_foliar': {
        'title': 'NPK 19:19:19 Spray',
        'sub': 'Water Soluble Foliar Fertilizer',
        'color': '#d97706',
        'bg': '#fffbeb',
        'icon': '🌱',
        'badge': 'CROP NUTRITION',
        'badge_bg': '#fef3c7',
        'desc': 'Rapid Foliage Recovery'
    },
    'yellow_traps': {
        'title': 'Yellow Sticky Traps',
        'sub': 'Non-toxic Whitefly Traps',
        'color': '#ca8a04',
        'bg': '#fefce8',
        'icon': '🪤',
        'badge': 'PEST TRAP',
        'badge_bg': '#fef08a',
        'desc': 'Vector and Whitefly Control'
    },
    'chlorothalonil': {
        'title': 'Chlorothalonil 75% WP',
        'sub': 'Broad Spectrum Protectant',
        'color': '#7c3aed',
        'bg': '#f5f3ff',
        'icon': '⚗️',
        'badge': 'PROTECTANT',
        'badge_bg': '#ede9fe',
        'desc': 'Target Spot and Early Blight'
    },
    'bordeaux_mixture': {
        'title': 'Bordeaux Mixture (1%)',
        'sub': 'Copper Sulphate + Lime Mix',
        'color': '#0891b2',
        'bg': '#ecfeff',
        'icon': '💧',
        'badge': 'TRADITIONAL',
        'badge_bg': '#cffafe',
        'desc': 'Rot and Canker Protection'
    },
    'bio_tonic': {
        'title': 'Seaweed Plant Tonic',
        'sub': 'Ascophyllum Bio-Stimulant',
        'color': '#0d9488',
        'bg': '#f0fdfa',
        'icon': '✨',
        'badge': 'BIO-TONIC',
        'badge_bg': '#ccfbf1',
        'desc': 'Immunity and Root Vigor'
    }
}

os.makedirs(os.path.join('static', 'img', 'products'), exist_ok=True)

for key, p in products.items():
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 280 200" width="280" height="200">
  <defs>
    <linearGradient id="grad_{key}" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{p['bg']}"/>
      <stop offset="100%" stop-color="#ffffff"/>
    </linearGradient>
  </defs>
  
  <!-- Card Background -->
  <rect x="8" y="8" width="264" height="184" rx="16" fill="url(#grad_{key})" stroke="{p['color']}" stroke-width="1.6"/>
  
  <!-- Header Badge -->
  <rect x="22" y="20" width="105" height="22" rx="11" fill="{p['badge_bg']}" stroke="{p['color']}" stroke-width="0.8"/>
  <text x="74" y="35" fill="{p['color']}" font-family="'Segoe UI', system-ui, sans-serif" font-size="10" font-weight="800" text-anchor="middle" letter-spacing="0.5">{p['badge']}</text>
  
  <!-- Icon Circle -->
  <circle cx="225" cy="42" r="22" fill="#ffffff" stroke="{p['color']}" stroke-width="1.5"/>
  <text x="225" y="49" font-size="22" text-anchor="middle">{p['icon']}</text>
  
  <!-- Product Title -->
  <text x="22" y="74" fill="#0f172a" font-family="'Segoe UI', system-ui, sans-serif" font-size="15" font-weight="800">{p['title']}</text>
  
  <!-- Subtitle -->
  <text x="22" y="94" fill="#475569" font-family="'Segoe UI', system-ui, sans-serif" font-size="11" font-weight="600">{p['sub']}</text>
  
  <!-- Divider -->
  <line x1="22" y1="110" x2="258" y2="110" stroke="#e2e8f0" stroke-width="1" stroke-dasharray="3,3"/>
  
  <!-- Key Feature Banner -->
  <rect x="22" y="122" width="236" height="52" rx="10" fill="#ffffff" stroke="#e2e8f0" stroke-width="1"/>
  <circle cx="42" cy="148" r="10" fill="{p['color']}"/>
  <path d="M38 148l3 3 6-6" stroke="#ffffff" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
  <text x="60" y="143" fill="#1e293b" font-family="'Segoe UI', system-ui, sans-serif" font-size="11" font-weight="700">{p['desc']}</text>
  <text x="60" y="159" fill="{p['color']}" font-family="'Segoe UI', system-ui, sans-serif" font-size="10" font-weight="600">Standard Agrochemical / Bio Spec</text>
</svg>"""
    filepath = os.path.join('static', 'img', 'products', f'{key}.svg')
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(svg)
    # Validate XML immediately
    ET.parse(filepath)
    print(f'Valid XML: {filepath}')

print('All 9 SVG product illustrations regenerated and verified!')
