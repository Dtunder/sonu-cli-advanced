import numpy as np
import matplotlib.pyplot as plt

class AstroCyberneticShadbalaController:
    """
    Astro-Cybernetic State-Space Controller simulating Shadbala planetary strengths.
    
    State Vector:
        x = [q, v]^T
        q: Manifestation Position (Life Path Alignment)
        v: Manifestation Velocity (Dynamic Momentum)
        
    System Dynamics:
        dx/dt = A(t)*x + B(t)*u + F*d(t)
    """
    def __init__(self, sthana_bala, dig_bala, kaala_bala, cheshta_bala, naisargika_bala, drik_bala):
        # Normalize inputs (typically Shadbala is measured in Shashtiamsas, where 60 Shashtiamsas = 1 Rupa)
        # Standard strong planet has > 300-400 Shashtiamsas (5-6 Rupas)
        self.sthana = sthana_bala / 60.0       # Positional Potential (Rupas)
        self.dig = dig_bala / 60.0             # Directional Alignment (Rupas)
        self.kaala = kaala_bala / 60.0         # Temporal Clock Sync (Rupas)
        self.cheshta = cheshta_bala / 60.0     # Dynamic Momentum (Rupas)
        self.naisargika = naisargika_bala / 60.0 # Intrinsic Gain (Rupas)
        self.drik = drik_bala / 60.0           # Aspect Coupling (Rupas, can be positive or negative)
        
        # Mechatronic Parameter Mapping
        # 1. Sthana Bala defines the potential well stiffness (restoring force)
        self.k_spring = max(0.1, self.sthana * 1.5)
        
        # 2. Dig Bala defines the directional alignment efficiency (cos of error angle)
        # High Dig Bala -> theta_err -> 0 -> efficiency -> 1.0
        self.theta_err = np.pi / 2.0 * exp_decay(self.dig, 5.0)
        self.b_efficiency = np.cos(self.theta_err)
        
        # 3. Naisargika Bala defines the intrinsic open-loop gain
        self.k0 = self.naisargika * 0.8
        
        # 4. Cheshta Bala defines the kinetic energy capacity and dynamic control authority
        self.mass = max(0.2, 5.0 / (self.cheshta + 0.1)) # High Cheshta -> lower virtual mass/inertia, higher agility
        self.u_max = self.cheshta * 2.0
        
        # 5. Kaala Bala defines the temporal sampling rate and time-varying parameter modulation frequency
        self.sampling_rate = max(10.0, self.kaala * 20.0) # Hz
        self.dt = 1.0 / self.sampling_rate
        
        # 6. Drik Bala defines the feedforward coupling / disturbance rejection
        # Positive Drik Bala acts as cooperative feedforward, negative as disturbance
        self.d_disturbance = -self.drik * 0.5
        
    def simulate(self, steps=200, setpoint=1.0):
        # State initialization: [position, velocity]
        x = np.array([0.0, 0.0])
        
        # PID Controller gains based on Shadbala components
        # Proportional gain: Sthana Bala (positional stability)
        # Integral gain: Cheshta Bala (retrograde/dynamic correction of steady-state error)
        # Derivative gain: Dig Bala (directional damping and alignment)
        kp = self.sthana * 2.0
        ki = self.cheshta * 0.5
        kd = self.dig * 1.0
        
        integral_error = 0.0
        prev_error = 0.0
        
        history_t = []
        history_x = []
        history_u = []
        
        t = 0.0
        for step in range(steps):
            # Temporal modulation of system matrix A based on Kaala Bala (diurnal/nocturnal cycles)
            # A = [[0, 1], [-k_spring/mass, -damping/mass]]
            damping = 0.5 + 0.2 * np.sin(2 * np.pi * self.kaala * t)
            
            A = np.array([
                [0.0, 1.0],
                [-self.k_spring / self.mass, -damping / self.mass]
            ])
            
            # Control input matrix B modulated by Dig Bala and Naisargika Bala
            B = np.array([0.0, (self.k0 * self.b_efficiency) / self.mass])
            
            # Error calculation
            error = setpoint - x[0]
            integral_error += error * self.dt
            derivative_error = (error - prev_error) / self.dt if self.dt > 0 else 0.0
            prev_error = error
            
            # Control signal (Cheshta Bala limits the maximum control effort)
            u = kp * error + ki * integral_error + kd * derivative_error
            u = np.clip(u, -self.u_max, self.u_max)
            
            # Disturbance from Drik Bala
            dist = self.d_disturbance * np.sin(t)
            
            # State-space derivative: dx/dt = A*x + B*u + Disturbance
            dx = A.dot(x) + B * u
            dx[1] += dist / self.mass # Disturbance affects acceleration
            
            # Euler integration
            x += dx * self.dt
            t += self.dt
            
            history_t.append(t)
            history_x.append(x.copy())
            history_u.append(u)
            
        return np.array(history_t), np.array(history_x), np.array(history_u)

def exp_decay(val, scale):
    return np.exp(-val / scale)

if __name__ == "__main__":
    # Example: Compare a Strong Sun (High Shadbala) vs a Weak Sun (Low Shadbala)
    # Shadbala values in Shashtiamsas (60 Shashtiamsas = 1 Rupa)
    # Strong Sun: Sthana=150, Dig=50, Kaala=120, Cheshta=80, Naisargika=60, Drik=20 (Total = 480)
    # Weak Sun: Sthana=50, Dig=10, Kaala=40, Cheshta=20, Naisargika=60, Drik=-30 (Total = 150)
    
    strong_sun = AstroCyberneticShadbalaController(150, 50, 120, 80, 60, 20)
    weak_sun = AstroCyberneticShadbalaController(50, 10, 40, 20, 60, -30)
    
    t_strong, x_strong, u_strong = strong_sun.simulate(steps=300, setpoint=1.0)
    t_weak, x_weak, u_weak = weak_sun.simulate(steps=300, setpoint=1.0)
    
    plt.figure(figsize=(12, 8))
    
    plt.subplot(2, 1, 1)
    plt.plot(t_strong, x_strong[:, 0], 'g-', label='Strong Sun (High Shadbala) - Manifestation Path')
    plt.plot(t_weak, x_weak[:, 0], 'r--', label='Weak Sun (Low Shadbala) - Manifestation Path')
    plt.axhline(1.0, color='k', linestyle=':', label='Target Setpoint')
    plt.title('Astro-Cybernetic Shadbala Simulation: Manifestation Trajectory')
    plt.xlabel('Time (t)')
    plt.ylabel('State q(t) (Manifestation)')
    plt.legend()
    plt.grid(True)
    
    plt.subplot(2, 1, 2)
    plt.plot(t_strong, u_strong, 'g-', label='Strong Sun Control Effort (Cheshta)')
    plt.plot(t_weak, u_weak, 'r--', label='Weak Sun Control Effort (Cheshta)')
    plt.title('Control Effort u(t) (Dynamic Willpower / Cheshta Bala)')
    plt.xlabel('Time (t)')
    plt.ylabel('Control Input u(t)')
    plt.legend()
    plt.grid(True)
    
    plt.tight_layout()
    plt.savefig('shadbala_simulation.png')
    print("Simulation completed. Plot saved as shadbala_simulation.png")
