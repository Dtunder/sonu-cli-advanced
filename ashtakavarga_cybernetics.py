import numpy as np
import matplotlib.pyplot as plt

class AshtakavargaCyberneticSystem:
    """
    Ashtakavarga modeled as a Discrete State-Space Convolution and Dot-Product Matrix.
    
    Natal State Vector:
        P = [Sun, Moon, Mars, Mercury, Jupiter, Venus, Saturn, Lagna] (1-based house indices)
    """
    def __init__(self, natal_positions):
        # natal_positions: dict of planet/Lagna to house (0 to 11)
        self.planets = ['Sun', 'Moon', 'Mars', 'Mercury', 'Jupiter', 'Venus', 'Saturn']
        self.references = self.planets + ['Lagna']
        self.natal = {k: v % 12 for k, v in natal_positions.items()}
        
        # Define standard Ashtakavarga contribution rules (simplified for demonstration,
        # but mathematically structured as circulant shift vectors).
        # In a real system, these are the exact binary vectors of auspicious houses.
        # For example, Sun's contribution relative to Sun (natal): houses 1, 2, 4, 7, 8, 9, 10, 11.
        self.rules = {
            'Sun': {
                'Sun': [0, 1, 3, 6, 7, 8, 9, 10], # 1-based: 1, 2, 4, 7, 8, 9, 10, 11
                'Moon': [2, 5, 9, 10],
                'Mars': [0, 1, 3, 6, 7, 8, 9, 10],
                'Mercury': [4, 5, 8, 10, 11],
                'Jupiter': [4, 5, 8, 10],
                'Venus': [5, 11],
                'Saturn': [0, 1, 3, 6, 7, 8, 9, 10],
                'Lagna': [2, 3, 5, 9, 10, 11]
            },
            'Moon': {
                'Sun': [2, 5, 6, 7, 8, 10],
                'Moon': [0, 2, 5, 6, 9, 10],
                'Mars': [1, 2, 4, 5, 8, 10],
                'Mercury': [0, 2, 3, 4, 6, 7, 9, 10],
                'Jupiter': [1, 3, 6, 7, 9, 10, 11],
                'Venus': [2, 3, 4, 6, 9, 10, 11],
                'Saturn': [2, 4, 5, 10],
                'Lagna': [2, 5, 9, 10]
            },
            'Mars': {
                'Sun': [2, 4, 5, 9, 10, 11],
                'Moon': [2, 5, 10],
                'Mars': [0, 1, 6, 7, 9, 10],
                'Mercury': [2, 4, 5, 10],
                'Jupiter': [5, 9, 10, 11],
                'Venus': [5, 7, 10, 11],
                'Saturn': [0, 3, 6, 7, 8, 10, 11],
                'Lagna': [0, 2, 5, 9, 10]
            },
            'Mercury': {
                'Sun': [4, 5, 8, 10, 11],
                'Moon': [1, 3, 5, 7, 9, 10],
                'Mars': [0, 1, 3, 6, 7, 8, 9, 10],
                'Mercury': [0, 2, 4, 5, 8, 10, 11],
                'Jupiter': [5, 7, 10, 11],
                'Venus': [0, 1, 2, 3, 4, 7, 8, 10],
                'Saturn': [0, 1, 3, 6, 7, 8, 9, 10],
                'Lagna': [0, 1, 3, 5, 7, 9, 10]
            },
            'Jupiter': {
                'Sun': [0, 1, 2, 3, 6, 7, 8, 10, 11],
                'Moon': [1, 4, 6, 8, 10, 11],
                'Mars': [0, 1, 3, 6, 7, 8, 9, 10],
                'Mercury': [0, 1, 3, 4, 5, 8, 9, 10, 11],
                'Jupiter': [0, 1, 2, 3, 6, 7, 8, 10, 11],
                'Venus': [1, 4, 5, 8, 10, 11],
                'Saturn': [2, 4, 5, 11],
                'Lagna': [0, 1, 3, 4, 5, 6, 8, 10, 11]
            },
            'Venus': {
                'Sun': [7, 10, 11],
                'Moon': [0, 1, 2, 3, 4, 7, 8, 10, 11],
                'Mars': [2, 4, 5, 8, 10, 11],
                'Mercury': [2, 4, 5, 8, 10],
                'Jupiter': [4, 7, 9, 10],
                'Venus': [0, 1, 2, 3, 4, 7, 9, 10, 11],
                'Saturn': [2, 3, 4, 7, 8, 9, 10],
                'Lagna': [0, 1, 2, 3, 4, 7, 10, 11]
            },
            'Saturn': {
                'Sun': [0, 1, 3, 6, 7, 8, 9, 10],
                'Moon': [2, 5, 10],
                'Mars': [2, 4, 5, 9, 10, 11],
                'Mercury': [5, 7, 8, 10, 11],
                'Jupiter': [4, 5, 10, 11],
                'Venus': [5, 10, 11],
                'Saturn': [2, 4, 5, 10],
                'Lagna': [0, 2, 3, 5, 9, 10]
            }
        }
        
        self.bav = {}
        self.sav = np.zeros(12, dtype=int)
        self._calculate_ashtakavarga()

    def _calculate_ashtakavarga(self):
        """
        Calculates Bhinnashtakavarga (BAV) for each planet and sums them to
        produce the Samudayashtakavarga (SAV).
        
        Mathematically, this is a circular convolution of the natal state vector
        with the binary contribution matrices.
        """
        for planet in self.planets:
            bav_vector = np.zeros(12, dtype=int)
            for ref in self.references:
                ref_pos = self.natal[ref]
                # Get the relative contribution rule
                rule_offsets = self.rules[planet][ref]
                for offset in rule_offsets:
                    # Circular shift relative to the reference position
                    target_house = (ref_pos + offset) % 12
                    bav_vector[target_house] += 1
            self.bav[planet] = bav_vector
            self.sav += bav_vector

    def get_bav(self, planet):
        return self.bav[planet]

    def get_sav(self):
        return self.sav

    def simulate_transit(self, transit_positions):
        """
        Simulates a planetary transit (Gochara) over the Ashtakavarga grid.
        
        The dynamic output y(t) is the dot product of the transit activation matrix
        and the BAV vectors.
        
        transit_positions: dict of planet to current transit house (0 to 11)
        """
        y_t = 0.0
        individual_contributions = {}
        for planet in self.planets:
            transit_house = transit_positions[planet] % 12
            # Dot product of transit activation (one-hot vector) and BAV
            points = self.bav[planet][transit_house]
            individual_contributions[planet] = points
            # Weight by Naisargika strength or treat as raw points
            y_t += points
            
        return y_t, individual_contributions

if __name__ == "__main__":
    # Example Natal Chart Positions (0-indexed houses, e.g., 0 = Aries/1st house)
    natal_chart = {
        'Sun': 0,      # Aries
        'Moon': 3,     # Cancer
        'Mars': 0,      # Aries
        'Mercury': 1,   # Taurus
        'Jupiter': 8,   # Sagittarius
        'Venus': 1,     # Taurus
        'Saturn': 9,    # Capricorn
        'Lagna': 0      # Aries Ascendant
    }
    
    system = AshtakavargaCyberneticSystem(natal_chart)
    sav = system.get_sav()
    
    print("--- Samudayashtakavarga (SAV) Point Distribution ---")
    for house in range(12):
        print(f"House {house + 1}: {sav[house]} points")
    print(f"Total SAV Points: {np.sum(sav)} (Expected: 337)")
    
    # Simulate a transit scenario
    # Scenario 1: Auspicious transit (Jupiter in House 9, Sun in House 1)
    transit_auspicious = {
        'Sun': 0,
        'Moon': 3,
        'Mars': 0,
        'Mercury': 1,
        'Jupiter': 8, # House 9 (Sagittarius)
        'Venus': 1,
        'Saturn': 9
    }
    
    # Scenario 2: Challenging transit (Saturn in House 8, Mars in House 8)
    transit_challenging = {
        'Sun': 7,      # House 8 (Scorpio)
        'Moon': 3,
        'Mars': 7,      # House 8 (Scorpio)
        'Mercury': 1,
        'Jupiter': 0,
        'Venus': 1,
        'Saturn': 7     # House 8 (Scorpio)
    }
    
    y_auspicious, contrib_a = system.simulate_transit(transit_auspicious)
    y_challenging, contrib_c = system.simulate_transit(transit_challenging)
    
    print("\n--- Transit Simulation ---")
    print(f"Auspicious Transit Score: {y_auspicious} points")
    print(f"Challenging Transit Score: {y_challenging} points")
    
    # Plot SAV distribution
    plt.figure(figsize=(10, 5))
    plt.bar(range(1, 13), sav, color='royalblue', edgecolor='black', alpha=0.8)
    plt.axhline(28, color='red', linestyle='--', label='Average Threshold (28 pts)')
    plt.axhline(30, color='green', linestyle=':', label='High Strength Threshold (30 pts)')
    plt.title('Samudayashtakavarga (SAV) Point Distribution')
    plt.xlabel('House')
    plt.ylabel('Points (Bindus)')
    plt.xticks(range(1, 13))
    plt.legend()
    plt.grid(axis='y', linestyle='--', alpha=0.7)
    plt.savefig('ashtakavarga_sav_distribution.png')
    print("\nSAV distribution plot saved as ashtakavarga_sav_distribution.png")
