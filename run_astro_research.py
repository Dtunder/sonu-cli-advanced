import os
import sys
import json
import time

# Ensure the sonu-cli-advanced folder is in path
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.append(BASE_DIR)

from batch_researcher import BatchResearcher

ASTROLOGY_PROBLEMS = [
    {
        "id": "AST-001",
        "topic": "Shadbala Calculations and Interpretation",
        "query": "Provide a comprehensive mathematical and interpretative guide to Shadbala (the six-fold source of planetary strength in Vedic Astrology: Sthana Bala, Dig Bala, Kaala Bala, Cheshta Bala, Naisargika Bala, Drik Bala). Explain the calculations of each component, their mechatronic equivalents (e.g., Cheshta Bala as kinetic energy or dynamic force, Dig Bala as directional feedback alignment), and how a high or low Shadbala value for each planet impacts the native's life path, psychology, and capacity to manifest results."
    },
    {
        "id": "AST-002",
        "topic": "Ashtakavarga Point Systems and Transit Vectors",
        "query": "Write a detailed manual on the Ashtakavarga system in Jyotish. Describe the calculations of Bhinnashtakavarga (BAV) and Samudayashtakavarga (SAV). Explain how to use the SAV point distributions (0-48 points per house) to predict planetary transits (Gocharas), identify auspicious time windows, and evaluate house strength. Draw a parallel between Ashtakavarga and discrete state-space systems or dot-product matrices in systems engineering."
    },
    {
        "id": "AST-003",
        "topic": "Nakshatra Padas and D9 Navamsha Coordinate Systems",
        "query": "Explain the division of the 27 Nakshatras into 4 Padas (quarters) each, making a total of 108 Padas. Detail how these Padas map mathematically to the D9 Navamsha chart (each Pada corresponding to one Navamsha sign). Discuss the concept of Vargottama (especially Pushkara Navamsha and Pushkara Bhaga) and how Nakshatra Padas reveal the sub-surface, evolutionary potential of planets in the natal chart."
    },
    {
        "id": "AST-004",
        "topic": "Astro-Cybernetics and Feedback Control Loops",
        "query": "Formulate a complete theoretical framework for 'Astro-Cybernetics'. Represent a natal chart as a closed-loop MIMO (Multiple-Input Multiple-Output) control system. Map the Lagna (Ascendant) as the System Controller, the Moon (Manas) as the Sensor/Error Detector, Mars (Prana) as the Actuator, and Saturn (Karma) as the Delay Line/Limiter. Explain how planetary aspects (Drishti) represent feedback lines and how Dashas act as time-varying gain schedules. Provide a conceptual diagram (in Markdown/text) showing the signal flow of this model."
    },
    {
        "id": "AST-005",
        "topic": "D10 Dashamsha and Career Architecture",
        "query": "Provide an in-depth study of the D10 Dashamsha divisional chart. Detail its mathematical construction and how to interpret it for career, professional success, power, and societal impact. Explain the role of the 10th house of the D1, the 10th house of the D10, and the significance of the D10 Lagna and its lord. Include guidelines on how to synthesise the D1 and D10 charts for career direction."
    },
    {
        "id": "AST-006",
        "topic": "D30 Trishamsha and Hidden Vulnerabilities",
        "query": "Analyze the D30 Trishamsha divisional chart, which represents obstacles, disease, subconscious fears, and moral/physical vulnerabilities. Detail its unique mathematical structure (which excludes the signs of Cancer and Leo) and how to identify karmic debts, chronic health challenges, and psychological blind spots."
    },
    {
        "id": "AST-007",
        "topic": "Planetary Transits from the Moon (Gocharas)",
        "query": "Explain the rules of Gochara (planetary transits) calculated from the Moon (Chandra Lagna). Explain why transits are read primarily from the Moon in Vedic Astrology, the impact of Jupiter, Saturn, Rahu, and Ketu transits, and the concept of Vedha (cancellation of transit effects). Explain how Gochara transits act as trigger events for active Vimshottari Dashas."
    },
    {
        "id": "AST-008",
        "topic": "Vimshottari Dasha Calculations and Bhukti Transitions",
        "query": "Provide an analytical guide to the Vimshottari Dasha system. Explain the mathematics of calculating the birth dasha balance from the Moon's Nakshatra longitude. Describe how to interpret the transition periods (Sandhi) between major dashas (e.g., Ketu-Venus transition, Sun-Moon transition) and the relationship dynamics between the Mahadasha lord (overall trend) and Bhukti lord (specific action)."
    },
    {
        "id": "AST-009",
        "topic": "Kala Sarpa Yoga and the Rahu-Ketu Axis",
        "query": "Provide a comprehensive analysis of Kala Sarpa and Kala Amrita Yogas, where all planets are hemmed between Rahu and Ketu. Discuss the psychological, karmic, and evolutionary meaning of the lunar nodes axis (Rahu as future obsession/expansion, Ketu as past mastery/detachment) and how this axis acts as an attractor state in the native's life trajectory."
    },
    {
        "id": "AST-010",
        "topic": "Panchanga Mathematics and Psychological Resonance",
        "query": "Detail the five limbs of the Vedic calendar (Panchanga): Tithi (lunar day), Vara (solar weekday), Nakshatra (lunar mansion), Yoga (soli-lunar relationship), and Karana (half-tithi). Explain the mathematical calculation of each element, their planetary rulers, and how they govern different dimensions of life (e.g., Vara for energy/vitality, Tithi for emotional relationships)."
    },
    {
        "id": "AST-011",
        "topic": "Retrograde Planets (Vakra Grahas) and Karmic Momentum",
        "query": "Analyze the phenomenon of planetary retrogradation (Vakra) in Jyotish. Explain how retrogradation increases a planet's Cheshta Bala (motional strength) and makes its expression intense, internalized, or unconventional. Discuss the karmic significance of retrograde planets as unresolved feedback loops from previous cycles."
    },
    {
        "id": "AST-012",
        "topic": "Arudha Lagna and Public Projection vs Internal Reality",
        "query": "Explain the calculation and meaning of Arudha Lagna (AL) and Upapada Lagna (UL). The Arudha represents the public projection, reputation, and how the world perceives the native, while the Lagna represents the true self. Detail how to analyze the relationship between the D1 Lagna and Arudha Lagna, and how Upapada Lagna governs marriage, partnership dynamics, and spouse characteristics."
    },
    {
        "id": "AST-013",
        "topic": "Muhurtha Mechanics for Launching Systems",
        "query": "Create a practical guide to Muhurtha (Electional Astrology) for technical launches (such as software deployments, starting trading bots, or initializing systems). Explain how to evaluate the Panchaka (five sources of purity), the strength of the Lagna at the time of launch, planetary hours (Hora), and the avoidance of Rahu Kalam and unfavorable Nakshatras."
    },
    {
        "id": "AST-014",
        "topic": "Dhana Yogas and Financial Systems Synthesis",
        "query": "Provide an in-depth study of Dhana Yogas (planetary combinations for wealth) and Daridra Yogas (combinations for financial loss). Explain the roles of the 2nd house (earned wealth, assets) and 11th house (gains, income cash-flow) in relation to the 1st, 5th, and 9th houses (Trikona lords). Map these combinations to the concept of financial leverage and asset accumulation in modern economic terms."
    },
    {
        "id": "AST-015",
        "topic": "Sound Physics, Mantras, and Yantras as Attractors",
        "query": "Analyze the science and methodology behind Vedic remedies (Upayas), focusing on Mantras and Yantras. Explain the concept of sound vibration frequencies (Mantra sound physics) interacting with the mind's neural states, and how geometric yantras act as visual focus attractors. Discuss this from a systems-stabilization and signal-noise filtering perspective."
    }
]

def main():
    problems_file = os.path.join(BASE_DIR, "astrology_problems.json")
    output_dir = r"G:\Meine Ablage\Astrology Vault\Research_Notes"
    
    # Save the problems list to JSON
    with open(problems_file, "w", encoding="utf-8") as f:
        json.dump(ASTROLOGY_PROBLEMS, f, indent=4, ensure_ascii=False)
    print(f"Saved problems list to {problems_file}")
    
    # Run the researcher
    researcher = BatchResearcher(problems_file=problems_file, output_dir=output_dir)
    import __main__
    __main__.ui = researcher.ui
    researcher.run()

if __name__ == "__main__":
    main()
