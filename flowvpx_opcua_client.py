import asyncio
import threading
import time
from datetime import datetime
import matplotlib.pyplot as plt
import serial  # Requires: pip install pyserial
from asyncua import Client

# Range Configuration for DAR
DAR_MIN = 2.0
DAR_MAX = 6.0

# Global exit flag
exit_flag = threading.Event()

# Serial Initialization (COM5)
try:
    ser = serial.Serial('COM5')
    ser.setRTS(False)  # Initialize to 5V
    print("Serial COM5 initialized. RTS set to 5V (Normal).")
except Exception as e:
    print(f"Serial Error: Could not open COM5. Using simulation mode. {e}")
    ser = None

def on_key_press(event):
    if event.key == 'escape':
        print("\n[EXIT] ESC detected. Shutting down...")
        exit_flag.set()

class GroupSubscriptionHandler:
    def __init__(self, plot_data_ref):
        self.latest_data = {}
        self.plot_data = plot_data_ref
        self.rts_status = 5.0 

    async def datachange_notification(self, node, val, data):
        node_info = await node.read_browse_name()
        name = node_info.Name
        self.latest_data[name] = val
        
        if len(self.latest_data) == 3:
            timestamp = datetime.now()
            dar_val = self.latest_data["DAR"]
            
            # --- Range Logic ---
            # If DAR is BETWEEN 2 and 6, set to 0V. Otherwise, 5V.
            if DAR_MIN <= dar_val <= DAR_MAX:
                self.rts_status = 0.0
                if ser: ser.setRTS(True)  # True = 0V on most TTL adapters
            else:
                self.rts_status = 5.0
                if ser: ser.setRTS(False) # False = 5V

            # Update Plotting Data
            self.plot_data['Time'].append(timestamp)
            self.plot_data['RTS'].append(self.rts_status)
            for key, value in self.latest_data.items():
                self.plot_data[key].append(value)
            
            print(f"[{timestamp.strftime('%H:%M:%S')}] DAR: {dar_val:.2f} -> RTS: {self.rts_status}V")
            self.latest_data.clear()

async def run_client(plot_data):
    url = "opc.tcp://localhost:4841/VptServer"
    try:
        async with Client(url=url) as client:
            handler = GroupSubscriptionHandler(plot_data)
            sub = await client.create_subscription(500, handler)
            nodes = ["ns=2;s=CycleData/Adc/AntibodyConcentration", 
                     "ns=2;s=CycleData/Adc/DAR", 
                     "ns=2;s=CycleData/Adc/DrugConcentration"]
            for nid in nodes:
                await sub.subscribe_data_change(client.get_node(nid))
            while not exit_flag.is_set():
                await asyncio.sleep(0.5)
    except Exception:
        exit_flag.set()

def live_plot_loop(plot_data):
    plt.ion()
    fig, (ax1, ax2, ax3, ax4) = plt.subplots(4, 1, figsize=(10, 10), sharex=True)
    fig.canvas.mpl_connect('key_press_event', on_key_press)
    
    metrics = [
        ('AntibodyConcentration', 'Antibody', 'mg/mL', ax1, 'blue'),
        ('DAR', 'DAR', 'ratio', ax2, 'green'),
        ('DrugConcentration', 'Drug', 'mg/mL', ax3, 'red'),
        ('RTS', 'RTS (TTL) Status', 'Volts', ax4, 'orange')
    ]

    while not exit_flag.is_set():
        if len(plot_data['Time']) > 0:
            for key, label, unit, ax, color in metrics:
                ax.clear()
                x, y = plot_data['Time'], plot_data[key]
                
                if key == 'RTS':
                    ax.step(x, y, where='post', color=color, label=f"{label} ({unit})")
                    ax.set_ylim(-1, 6) # Lock RTS Y-axis for clarity
                else:
                    ax.plot(x, y, color=color, marker='o', label=f"{label} ({unit})")
                    for i, val in enumerate(y):
                        ax.annotate(f"{val:.1f}", (x[i], y[i]), textcoords="offset points", xytext=(0,5), ha='center', fontsize=7)

                # Visualizing the 2-6 range on the DAR plot
                if key == 'DAR':
                    ax.axhspan(DAR_MIN, DAR_MAX, color='gray', alpha=0.2, label='0V Range')
                    ax.axhline(y=DAR_MIN, color='black', linestyle='--', linewidth=0.8)
                    ax.axhline(y=DAR_MAX, color='black', linestyle='--', linewidth=0.8)
                
                ax.legend(loc='upper left', fontsize=8)
                ax.grid(True, alpha=0.3)

            plt.xticks(rotation=45)
            plt.tight_layout()
            if len(plot_data['Time']) > 20:
                for k in plot_data: plot_data[k] = plot_data[k][-20:]
        
        if not plt.fignum_exists(fig.number): break
        plt.pause(0.1)
    
    if ser: ser.close()
    plt.close('all')

if __name__ == "__main__":
    data = {'Time': [], 'AntibodyConcentration': [], 'DAR': [], 'DrugConcentration': [], 'RTS': []}
    threading.Thread(target=lambda: asyncio.run(run_client(data)), daemon=True).start()
    live_plot_loop(data)
