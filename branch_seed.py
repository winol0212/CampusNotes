"""
Rich content for the non-MCA branches
======================================
Winol asked for every branch to feel as alive as MCA: Information
Technology, Electronics, Mechanical and Civil each get their own faculty,
students (Semesters 1, 3 and 5), subjects, notes, assignments with
submissions, announcements, timetable, previous papers, Important Topics,
doubt-board threads, exam preparation and analytics-visible activity.

Everything is idempotent and keyed (username / subject code / title /
natural key): running on every boot inserts only what is missing, refreshes
seeded timestamps relative to the boot date (stored naive UTC, shown IST),
and never duplicates rows or wipes user data. All people are clearly demo
accounts with the usual demo passwords (student123 / faculty123).
"""
import json
import os
from datetime import datetime, timedelta, time

from werkzeug.security import generate_password_hash

from models import (db, User, Subject, Note, Assignment, Submission,
                    Announcement, Notification, Bookmark, Rating, Comment,
                    QuizAttempt, QuizAnswer, ExamSubject, SyllabusItem,
                    PlanSettings, StudySession, FlashcardReview,
                    PreviousPaper, ImportantQuestion, QuestionPrep,
                    FocusSession, Doubt, DoubtReply, FacultySubject,
                    TimetableEntry)
import ai_module
import tzutil

# --------------------------------------------------------------------------
# Data. Subject tuple:
# (code, name, semester, faculty index, overview, note titles,
#  [(concept, definition) x6], assignment task)
# --------------------------------------------------------------------------
BRANCHES = {
    'Information Technology': {
        'prefix': 'IT', 'room': 'IT',
        'faculty': [('itnikhil', 'Dr. Nikhil Menon'), ('itshreya', 'Prof. Shreya Kulkarni'),
                    ('itvarun', 'Prof. Varun Desai'), ('itnisha', 'Dr. Nisha Thomas')],
        'students': [('itdev', 'Dev Patil', 1), ('itmaya', 'Maya Nair', 1),
                     ('itkabir', 'Kabir Singh', 1), ('itzoya', 'Zoya Khan', 3),
                     ('itaditya', 'Aditya Verma', 3), ('ittanvi', 'Tanvi Joshi', 3),
                     ('itomkar', 'Omkar Jadhav', 5), ('itsara', 'Sara Mathew', 5),
                     ('itnaveen', 'Naveen Kumar', 5)],
        'subjects': [
            ('IT101', 'Programming in C', 1, 0,
             'Programming in C builds the foundation for every later computing subject, from data structures to operating systems.',
             ('C Basics: Variables, Operators and Control Flow',
              'Functions, Arrays and Pointers in C'),
             [('Variables and data types', 'named storage whose type decides the values it can hold and the operations allowed on it'),
              ('Operators', 'symbols such as +, %, && and ++ that compute, compare and combine values in an expression'),
              ('Conditional statements', 'if-else and switch statements that choose which block of code runs based on a condition'),
              ('Loops', 'for, while and do-while structures that repeat a block until a condition becomes false'),
              ('Functions', 'reusable blocks of code with parameters and a return value that break a program into small testable pieces'),
              ('Arrays and pointers', 'arrays store many values of one type together, while pointers store memory addresses and enable direct access')],
             'Write C programs for matrix multiplication, string reversal without library functions, and a menu-driven student marks record using structures.'),
            ('IT102', 'Digital Logic Design', 1, 1,
             'Digital logic explains how computers represent information with bits and build every operation from simple gates.',
             ('Number Systems, Boolean Algebra and Logic Gates',
              'Karnaugh Maps, Combinational and Sequential Circuits'),
             [('Number systems', 'binary, octal and hexadecimal representations of values, with conversions between them'),
              ('Boolean algebra', 'the algebra of true and false values used to simplify logical expressions'),
              ('Logic gates', 'AND, OR, NOT, NAND, NOR and XOR building blocks that implement Boolean functions in hardware'),
              ('Karnaugh maps', 'a visual method for simplifying Boolean expressions by grouping adjacent ones'),
              ('Combinational circuits', 'circuits such as adders, multiplexers and decoders whose output depends only on current inputs'),
              ('Sequential circuits', 'circuits with memory, built from flip-flops, whose output also depends on past inputs')],
             'Design a 4-bit adder-subtractor and a BCD to seven-segment decoder, simplify both with Karnaugh maps, and verify truth tables.'),
            ('IT301', 'Data Structures', 3, 0,
             'Data structures decide how efficiently a program stores, searches and updates information as input size grows.',
             ('Arrays, Linked Lists, Stacks and Queues',
              'Trees, Graphs, Sorting and Hashing'),
             [('Arrays and linked lists', 'arrays give constant-time indexing, while linked lists insert and delete by rewiring node pointers'),
              ('Stacks', 'last-in first-out structures used in expression evaluation, undo features and function calls'),
              ('Queues', 'first-in first-out structures used in scheduling, buffering and breadth-first search'),
              ('Trees', 'hierarchical structures where binary search trees keep keys ordered for fast search'),
              ('Graphs', 'vertices joined by edges, traversed with breadth-first and depth-first search'),
              ('Sorting and hashing', 'sorting orders data for searching, while hashing maps keys to table slots for near constant-time lookup')],
             'Implement a linked-list based stack and queue, binary search tree traversals, and compare bubble, merge and quick sort timings.'),
            ('IT302', 'Operating Systems', 3, 3,
             'An operating system manages processes, memory, files and devices so many programs can share one computer safely.',
             ('Processes, Threads and CPU Scheduling',
              'Memory Management, Deadlock and File Systems'),
             [('Processes and threads', 'a process is a running program with its own memory, while threads share memory inside a process'),
              ('CPU scheduling', 'algorithms such as FCFS, SJF and round robin that decide which ready process runs next'),
              ('Synchronisation', 'semaphores and monitors that prevent race conditions when threads share data'),
              ('Deadlock', 'a circular wait where processes hold resources and wait forever for each other'),
              ('Memory management', 'paging and segmentation that map virtual addresses to physical memory frames'),
              ('File systems', 'the organisation of files and directories on disk with allocation, free-space and protection rules')],
             'Simulate FCFS, SJF and round-robin scheduling, compute average waiting time, and implement the bankers algorithm for deadlock avoidance.'),
            ('IT501', 'Computer Networks', 5, 2,
             'Computer networks connect devices so they can exchange data reliably, from a classroom LAN to the global internet.',
             ('Network Models, Data Link Layer and IP Addressing',
              'Routing, TCP/UDP and Application Layer Protocols'),
             [('OSI and TCP/IP models', 'layered models that split networking into physical, link, network, transport and application responsibilities'),
              ('Data link layer', 'framing, error detection with CRC and flow control between directly connected devices'),
              ('IP addressing and subnetting', 'IPv4 addresses split into network and host parts, with subnet masks creating smaller networks'),
              ('Routing', 'choosing paths for packets across networks with distance-vector and link-state algorithms'),
              ('TCP and UDP', 'TCP gives reliable ordered delivery with acknowledgements, while UDP is fast and connectionless'),
              ('Application layer', 'protocols such as DNS, HTTP, FTP and SMTP that user applications speak directly')],
             'Design a subnetting plan for a campus with four departments, capture HTTP and DNS traffic, and compare TCP and UDP behaviour.'),
        ],
        'announcements': [
            ('IT hackathon and coding club registrations open', 0, True, 'student',
             'The IT coding club is registering teams for the inter-college hackathon and weekly coding practice. Semesters 1, 3 and 5 can all participate; mentors will be assigned per team.'),
            ('Data Structures and Operating Systems unit tests', 3, True, 'student',
             'Semester 3 unit tests for Data Structures and Operating Systems are next week. Check Important Topics and previous papers in Exam Preparation.'),
            ('Guest talk: careers in networks and cloud', 2, False, 'all',
             'An industry talk on network engineering, cloud roles and certifications will be held in the IT seminar hall. Bring questions on internships and projects.'),
        ],
        'doubts': [
            (2, 'itzoya', 'Why is deleting from the middle of a linked list faster than deleting from an array?', True,
             'An array must shift every later element to fill the gap, which is O(n). A linked list only rewires two pointers once you reach the node, so the deletion step itself is O(1).'),
            (3, 'itaditya', 'Round robin looks fair, but why can a very small time quantum make the system slower?', True,
             'Every switch saves and restores process state. With a tiny quantum, the CPU spends a large share of time context switching instead of doing useful work.'),
            (4, 'itomkar', 'When should an application choose UDP instead of TCP?', False,
             'Choose UDP when speed matters more than perfect delivery, such as live video, games and DNS lookups. TCP suits files, web pages and anything that must arrive complete and in order.'),
            (0, 'itdev', 'What is the difference between passing an array and passing a single variable to a C function?', True,
             'A single variable is passed by value, so the function gets a copy. An array name decays to a pointer to its first element, so the function can modify the original elements.'),
        ],
    },
    'Electronics': {
        'prefix': 'EC', 'room': 'EC',
        'faculty': [('ecpranav', 'Dr. Pranav Hegde'), ('ecsowmya', 'Prof. Sowmya Reddy'),
                    ('ecvinod', 'Dr. Vinod Kumar'), ('ecdeepa', 'Prof. Deepa Shenoy')],
        'students': [('ecabhi', 'Abhi Raj', 1), ('ecgeeta', 'Geeta Rao', 1),
                     ('ecrishi', 'Rishi Anand', 1), ('ecpooja', 'Pooja Shetty', 3),
                     ('ecmanoj', 'Manoj Kumar', 3), ('ecshruti', 'Shruti Patil', 3),
                     ('ecakash', 'Akash Nair', 5), ('ecrekha', 'Rekha Menon', 5),
                     ('ecsandeep', 'Sandeep Rao', 5)],
        'subjects': [
            ('EC101', 'Basic Electronics', 1, 0,
             'Basic electronics introduces the semiconductor devices that amplify, switch and process signals in every modern gadget.',
             ('Semiconductors, Diodes and Rectifiers',
              'Transistors, Amplifiers and Op-Amp Basics'),
             [('Semiconductors', 'materials such as silicon whose conductivity is controlled by doping with impurities'),
              ('PN junction diode', 'a one-way device that conducts in forward bias and blocks in reverse bias'),
              ('Rectifiers', 'diode circuits that convert alternating current into pulsating direct current'),
              ('Bipolar junction transistor', 'a three-terminal device where a small base current controls a larger collector current'),
              ('Transistor amplifiers', 'circuits that use a biased transistor to increase the amplitude of a small signal'),
              ('Operational amplifiers', 'high-gain integrated amplifiers used with feedback for summing, filtering and comparison')],
             'Plot diode characteristics, build half-wave and full-wave rectifiers, and measure ripple with and without a capacitor filter.'),
            ('EC102', 'Electrical Circuits', 1, 1,
             'Electrical circuit analysis gives the laws and theorems needed to predict currents and voltages in any network.',
             ('Kirchhoff Laws and Network Theorems',
              'AC Circuits, Resonance and Three-Phase Systems'),
             [('Kirchhoff laws', 'KCL says currents at a node sum to zero, and KVL says voltages around a loop sum to zero'),
              ('Network theorems', 'Thevenin, Norton and superposition methods that simplify complex networks'),
              ('AC phasors', 'rotating vectors that represent sinusoidal voltage and current with magnitude and phase'),
              ('Resonance', 'the condition where inductive and capacitive reactances cancel and current peaks'),
              ('Three-phase systems', 'three alternating supplies 120 degrees apart that deliver power efficiently to motors'),
              ('Transformers', 'devices that step AC voltage up or down through magnetic coupling between windings')],
             'Verify Thevenin and Norton theorems in the lab, measure series resonance, and calculate three-phase power for a balanced load.'),
            ('EC301', 'Analog Circuits', 3, 0,
             'Analog circuits process continuous signals, shaping amplification, filtering and waveform generation in real hardware.',
             ('Differential Amplifiers and Op-Amp Applications',
              'Active Filters, Feedback and Oscillators'),
             [('Differential amplifier', 'a pair of transistors that amplifies the difference between two inputs and rejects common noise'),
              ('Op-amp applications', 'inverting, non-inverting, summing, integrator and differentiator circuits built with feedback resistors'),
              ('Active filters', 'op-amp filters that pass or reject frequency bands without bulky inductors'),
              ('Feedback amplifiers', 'circuits that return part of the output to the input to stabilise gain and bandwidth'),
              ('Oscillators', 'circuits that generate periodic waveforms using positive feedback and a frequency-selective network'),
              ('555 timer', 'a versatile IC used in astable and monostable modes for pulses, delays and waveform generation')],
             'Design an inverting amplifier, a second-order low-pass filter and a 555 astable oscillator; compare measured and calculated values.'),
            ('EC302', 'Digital System Design', 3, 2,
             'Digital system design turns Boolean logic into counters, registers and controllers implemented in hardware.',
             ('Combinational Design: Multiplexers and Decoders',
              'Flip-Flops, Counters, Registers and State Machines'),
             [('Combinational design', 'designing adders, comparators and code converters from truth tables and simplified expressions'),
              ('Multiplexers and decoders', 'circuits that select one input line or activate one output line based on select bits'),
              ('Flip-flops', 'SR, JK, D and T memory elements that store one bit and change on a clock edge'),
              ('Counters', 'sequential circuits that step through a fixed sequence of states with every clock pulse'),
              ('Shift registers', 'flip-flop chains that move bits serially for data conversion and delay'),
              ('Finite state machines', 'controllers modelled as states and transitions, implemented with flip-flops and logic')],
             'Design a modulo-10 counter and a traffic-light state machine, simulate the waveforms, and implement one design in Verilog.'),
            ('EC501', 'Microcontrollers and Embedded Systems', 5, 3,
             'Embedded systems combine a microcontroller, sensors and firmware to control devices from washing machines to satellites.',
             ('8051 Architecture, Addressing and Instruction Set',
              'Timers, Interrupts, Serial Communication and Interfacing'),
             [('8051 architecture', 'an 8-bit microcontroller with CPU, RAM, ROM, timers, serial port and I/O ports on one chip'),
              ('Addressing modes', 'immediate, register, direct, indirect and indexed ways of specifying operands in instructions'),
              ('Timers and counters', 'hardware counters that generate delays and measure external events without wasting CPU time'),
              ('Interrupts', 'signals that pause the main program to service urgent events such as a key press'),
              ('Serial communication', 'UART transfer of bytes one bit at a time between the controller and other devices'),
              ('Interfacing', 'connecting LEDs, LCDs, keypads, sensors and motors through ports and driver circuits')],
             'Write embedded C programs for LED patterns, a timer-based delay, serial echo, and temperature display using a sensor and LCD.'),
        ],
        'announcements': [
            ('Electronics project expo registrations open', 0, True, 'student',
             'Registrations are open for the Electronics project expo. Teams from Semesters 1, 3 and 5 can exhibit circuits, embedded systems and IoT prototypes.'),
            ('Analog and Digital unit tests next week', 2, True, 'student',
             'Semester 3 unit tests for Analog Circuits and Digital System Design are next week. Previous papers and Important Topics are updated.'),
            ('Guest lecture: VLSI and embedded careers', 3, False, 'all',
             'A guest lecture on VLSI design, embedded systems and semiconductor careers will be held in the EC seminar hall.'),
        ],
        'doubts': [
            (2, 'ecpooja', 'Why does negative feedback reduce amplifier gain but still get used everywhere?', True,
             'It trades excess gain for stability: bandwidth increases, distortion and noise fall, and gain depends mainly on resistor ratios instead of transistor parameters.'),
            (3, 'ecmanoj', 'What is the practical difference between a latch and a flip-flop?', True,
             'A latch is level-sensitive and transparent while enable is active. A flip-flop is edge-triggered, so it samples the input only at the clock edge, which makes timing predictable.'),
            (4, 'ecakash', 'When should I use an interrupt instead of polling a sensor in embedded code?', False,
             'Use interrupts for urgent or infrequent events so the CPU can do other work. Polling is simpler when timing is relaxed and the check is cheap.'),
            (0, 'ecabhi', 'Why does a diode need about 0.7 V before it conducts properly?', True,
             'That is the silicon barrier potential. Forward bias must overcome the depletion region built-in voltage before large current flows.'),
        ],
    },
    'Mechanical': {
        'prefix': 'ME', 'room': 'ME',
        'faculty': [('mesanjay', 'Dr. Sanjay Patil'), ('memadhuri', 'Prof. Madhuri Rao'),
                    ('meashok', 'Dr. Ashok Shetty'), ('mevidya', 'Prof. Vidya Kamath')],
        'students': [('mebalaji', 'Balaji R', 1), ('mekeerthi', 'Keerthi S', 1),
                     ('menitin', 'Nitin Kumar', 1), ('meshridhar', 'Shridhar Bhat', 3),
                     ('mepallavi', 'Pallavi Desai', 3), ('megirish', 'Girish Nayak', 3),
                     ('meharsha', 'Harsha Vardhan', 5), ('mepoornima', 'Poornima Rai', 5),
                     ('mesatish', 'Satish Kumar', 5)],
        'subjects': [
            ('ME101', 'Engineering Mechanics', 1, 0,
             'Engineering mechanics applies force, motion and energy principles to predict how structures and machines behave.',
             ('Force Systems, Equilibrium and Friction',
              'Centroid, Kinematics and Work-Energy Methods'),
             [('Force systems', 'combinations of forces resolved into components and combined into a single resultant'),
              ('Equilibrium', 'the state where the sum of forces and sum of moments on a body are both zero'),
              ('Friction', 'resistance between surfaces, described by the coefficient of friction and limiting friction'),
              ('Centroid and moment of inertia', 'the geometric centre of an area and its resistance to bending or rotation'),
              ('Kinematics', 'description of motion through displacement, velocity and acceleration without forces'),
              ('Work and energy', 'methods relating force, distance, kinetic energy and potential energy in moving systems')],
             'Solve resultant force, ladder friction, centroid of a composite section, and projectile motion problems with free-body diagrams.'),
            ('ME102', 'Manufacturing Processes', 1, 1,
             'Manufacturing processes transform raw material into useful products through casting, forming, welding and machining.',
             ('Casting, Forming and Welding Processes',
              'Machining, CNC and Additive Manufacturing'),
             [('Casting', 'pouring molten metal into a mould cavity where it solidifies into the required shape'),
              ('Forming', 'shaping metal by plastic deformation through forging, rolling, extrusion and drawing'),
              ('Welding', 'joining metals by fusion, including arc, gas and resistance welding processes'),
              ('Lathe machining', 'rotating a workpiece against a cutting tool for turning, facing and threading'),
              ('Milling and drilling', 'rotary cutters and drills that produce flat surfaces, slots and holes'),
              ('CNC and additive manufacturing', 'computer-controlled machining and layer-by-layer 3D printing for precision and prototypes')],
             'Prepare process sheets for a stepped shaft and a welded bracket, including tools, parameters, inspection and safety precautions.'),
            ('ME301', 'Thermodynamics', 3, 2,
             'Thermodynamics studies energy conversion in engines, power plants and refrigeration systems through fundamental laws.',
             ('Laws of Thermodynamics and Steam Properties',
              'Power Cycles, Refrigeration and Entropy'),
             [('First law', 'energy is conserved: heat supplied equals work done plus change in internal energy'),
              ('Second law', 'heat cannot flow spontaneously from cold to hot, and no engine is perfectly efficient'),
              ('Steam properties', 'saturation temperature, dryness fraction and enthalpy read from steam tables and Mollier charts'),
              ('Rankine cycle', 'the vapour power cycle used in steam power plants with boiler, turbine, condenser and pump'),
              ('Otto and Diesel cycles', 'air-standard cycles modelling petrol and diesel engines with different heat-addition processes'),
              ('Refrigeration', 'removing heat from a cold space, measured by coefficient of performance')],
             'Calculate Rankine cycle efficiency, Otto and Diesel cycle work output, and COP of a vapour compression refrigerator.'),
            ('ME302', 'Strength of Materials', 3, 0,
             'Strength of materials predicts stress, strain and deflection so components carry loads safely without failure.',
             ('Stress, Strain and Bending of Beams',
              'Torsion, Columns and Deflection'),
             [('Stress and strain', 'internal force per unit area and the resulting deformation per unit length'),
              ('Shear force and bending moment', 'diagrams showing internal shear and moment along a loaded beam'),
              ('Bending stress', 'stress varying linearly across a beam section, maximum at the outer fibres'),
              ('Torsion', 'twisting of shafts, relating torque, angle of twist and shear stress'),
              ('Columns and buckling', 'long compression members failing by lateral buckling, analysed with Euler formula'),
              ('Deflection', 'bending displacement of beams calculated by integration, moment-area or energy methods')],
             'Draw shear force and bending moment diagrams, design a solid shaft for torsion, and check a column for buckling load.'),
            ('ME501', 'Machine Design', 5, 3,
             'Machine design combines mechanics, materials and manufacturing to create safe, economical and reliable machine elements.',
             ('Design Process, Factor of Safety and Fatigue',
              'Shafts, Bearings, Gears and Springs'),
             [('Design process', 'defining requirements, synthesising solutions, analysing stresses and detailing for manufacture'),
              ('Factor of safety', 'the margin between allowable and working stress that covers uncertainty in loads and material'),
              ('Fatigue', 'failure under repeated cyclic loading below yield strength, assessed with S-N curves'),
              ('Shafts and keys', 'rotating elements transmitting torque, sized for strength, stiffness and critical speed'),
              ('Bearings', 'rolling and sliding supports selected by load, speed, life and lubrication'),
              ('Gears and springs', 'toothed wheels transmitting motion and elastic elements storing energy or absorbing shock')],
             'Design a shaft with keys and bearings for a given power and speed, check fatigue life, and select a helical compression spring.'),
        ],
        'announcements': [
            ('Mechanical design and robotics club registrations', 0, True, 'student',
             'The Mechanical design and robotics club is registering members from Semesters 1, 3 and 5 for CAD practice, robotics and project mentoring.'),
            ('Thermodynamics and Strength of Materials unit tests', 2, True, 'student',
             'Semester 3 unit tests for Thermodynamics and Strength of Materials are next week. Formula sheets and Important Topics are updated.'),
            ('Industry visit: manufacturing plant', 1, False, 'all',
             'An industry visit to a manufacturing plant is planned for Mechanical students. Interested students should register with their class teacher.'),
        ],
        'doubts': [
            (2, 'meshridhar', 'Why can no heat engine reach 100 percent efficiency even with perfect insulation?', True,
             'The second law requires some heat to be rejected to a cold reservoir. The Carnot limit depends on the hot and cold absolute temperatures and is always below 100 percent.'),
            (3, 'mepallavi', 'Where is bending stress maximum in a beam, and why?', True,
             'At the outermost fibres, farthest from the neutral axis, because bending stress varies linearly with distance from the neutral axis.'),
            (4, 'meharsha', 'How do I choose a factor of safety for a shaft design problem?', False,
             'Base it on load uncertainty, material data reliability, consequences of failure and standard codes. Exam problems usually state it or expect a justified value between 1.5 and 3 for ductile shafts.'),
            (0, 'mebalaji', 'What is the difference between mass and weight in mechanics problems?', True,
             'Mass is the amount of matter in kilograms. Weight is the gravitational force on that mass, measured in newtons, equal to mass times g.'),
        ],
    },
    'Civil': {
        'prefix': 'CE', 'room': 'CE',
        'faculty': [('ceramesh', 'Dr. Ramesh Babu'), ('celatha', 'Prof. Latha Menon'),
                    ('cemahesh', 'Dr. Mahesh Gowda'), ('cesunita', 'Prof. Sunita Rao')],
        'students': [('ceanil', 'Anil Kumar', 1), ('cebhavya', 'Bhavya Shetty', 1),
                     ('cecharan', 'Charan Raj', 1), ('cedhanya', 'Dhanya Nair', 3),
                     ('ceelias', 'Elias Thomas', 3), ('cefarhan', 'Farhan Ahmed', 3),
                     ('cegayathri', 'Gayathri Devi', 5), ('ceharish', 'Harish Patil', 5),
                     ('ceindu', 'Indu Prakash', 5)],
        'subjects': [
            ('CE101', 'Engineering Graphics', 1, 0,
             'Engineering graphics is the visual language engineers use to communicate shapes, sizes and construction details.',
             ('Scales, Orthographic Projection and Section Views',
              'Isometric Views, Dimensioning and CAD Basics'),
             [('Scales', 'ratios that represent large or small objects accurately on a drawing sheet'),
              ('Orthographic projection', 'front, top and side views obtained by projecting an object onto perpendicular planes'),
              ('Section views', 'views imagining the object cut open to reveal internal features clearly'),
              ('Isometric views', 'pictorial drawings showing three faces of an object in one view'),
              ('Dimensioning', 'placing sizes, tolerances and notes so a drawing can be manufactured without guessing'),
              ('CAD basics', 'computer-aided drafting with layers, blocks, snaps and plotting for precise drawings')],
             'Draw orthographic views of a stepped block, its sectional front view, and an isometric view with complete dimensioning.'),
            ('CE102', 'Surveying', 1, 1,
             'Surveying measures land, levels and positions accurately so roads, buildings and boundaries are set out correctly.',
             ('Chain, Compass and Levelling Surveys',
              'Theodolite, Total Station and Contouring'),
             [('Chain surveying', 'measuring distances with a chain or tape and plotting triangles for small areas'),
              ('Compass surveying', 'measuring magnetic bearings of lines to determine directions and traverse angles'),
              ('Levelling', 'finding reduced levels of points using a dumpy level, staff and height-of-instrument method'),
              ('Theodolite', 'an instrument measuring horizontal and vertical angles precisely for traverses and setting out'),
              ('Total station and GPS', 'electronic distance measurement and satellite positioning for fast accurate surveys'),
              ('Contouring', 'joining points of equal elevation to represent terrain shape, slope and drainage')],
             'Complete a closed traverse, a levelling run with rise-and-fall checks, and plot contours for the college ground survey.'),
            ('CE301', 'Structural Analysis', 3, 2,
             'Structural analysis determines forces, moments and deflections so beams, trusses and frames can be designed safely.',
             ('Determinate Structures, Trusses and Moment Diagrams',
              'Slope Deflection, Moment Distribution and Influence Lines'),
             [('Determinate structures', 'structures whose reactions are found from equilibrium equations alone'),
              ('Truss analysis', 'finding member forces by joint and section methods in pin-jointed frameworks'),
              ('Shear and moment diagrams', 'graphs of internal shear and bending moment that locate maximum values in beams'),
              ('Slope deflection method', 'relating end moments of a member to joint rotations and displacements'),
              ('Moment distribution', 'iterative balancing of unbalanced moments at rigid joints using distribution factors'),
              ('Influence lines', 'diagrams showing how a reaction or moment changes as a unit load moves across a structure')],
             'Analyse a compound truss, draw shear and moment diagrams, and solve a continuous beam by moment distribution.'),
            ('CE302', 'Concrete Technology', 3, 3,
             'Concrete technology covers materials, mix design, placing and curing that decide the strength and durability of structures.',
             ('Cement, Aggregates and Workability',
              'Mix Design, Curing, Testing and Durability'),
             [('Cement', 'the binder whose hydration reaction glues aggregates into artificial stone'),
              ('Aggregates', 'sand and coarse stone forming most of concrete volume and affecting strength and workability'),
              ('Water-cement ratio', 'the key ratio controlling strength and durability: lower is stronger but less workable'),
              ('Workability', 'ease of mixing, placing and compacting fresh concrete, measured by the slump test'),
              ('Mix design', 'proportioning cement, water and aggregates to reach target strength economically'),
              ('Curing and testing', 'keeping concrete moist for hydration and verifying strength with cube tests')],
             'Design an M25 concrete mix, perform slump and cube tests, and report water-cement ratio, curing and durability precautions.'),
            ('CE501', 'Transportation Engineering', 5, 0,
             'Transportation engineering plans, designs and maintains highways, railways and traffic systems for safe movement.',
             ('Highway Alignment and Geometric Design',
              'Pavements, Traffic Engineering and Road Safety'),
             [('Highway alignment', 'choosing the route considering terrain, traffic, cost, environment and obligatory points'),
              ('Geometric design', 'sight distance, curves, gradients and cross-section elements designed for vehicle speed'),
              ('Pavements', 'flexible and rigid road layers that distribute wheel loads to the subgrade'),
              ('Traffic engineering', 'studying traffic volume, speed, capacity and signal timing at intersections'),
              ('Railway engineering', 'track components, gradients, curves and station layout for rail transport'),
              ('Road safety', 'audits, signs, markings and geometric improvements that reduce crashes')],
             'Design horizontal and vertical curves for a highway stretch, estimate pavement thickness, and prepare a traffic count and signal timing plan.'),
        ],
        'announcements': [
            ('Civil site visit and surveying camp registrations', 0, True, 'student',
             'Registrations are open for the Civil site visit and surveying camp. Semesters 1, 3 and 5 should register with their class teachers and carry field books.'),
            ('Structural Analysis and Concrete Technology unit tests', 2, True, 'student',
             'Semester 3 unit tests for Structural Analysis and Concrete Technology are next week. Previous papers and Important Topics are updated.'),
            ('Guest lecture: smart and sustainable infrastructure', 3, False, 'all',
             'A guest lecture on smart cities, sustainable materials and infrastructure careers will be held in the Civil seminar hall.'),
        ],
        'doubts': [
            (2, 'cedhanya', 'How do I know whether a truss is determinate before solving it?', True,
             'Check m + r = 2j, where m is members, r reactions and j joints. Equality with stable geometry means statically determinate.'),
            (3, 'ceelias', 'Why does adding more water to concrete reduce its strength?', True,
             'Extra water raises the water-cement ratio and leaves pores after evaporation. Those voids reduce density and load-carrying area, so strength and durability fall.'),
            (4, 'cegayathri', 'What decides whether a road needs a flexible or rigid pavement?', False,
             'Traffic load, subgrade strength, climate, material availability and life-cycle cost. Rigid pavements suit heavy traffic and weak subgrades; flexible pavements are cheaper initially and easier to repair.'),
            (0, 'ceanil', 'Why are three orthographic views needed instead of one drawing?', True,
             'One view hides depth and internal features. Front, top and side views together define every dimension and shape unambiguously.'),
        ],
    },
}

ALL_FACULTY = [(u, name, branch) for branch, d in BRANCHES.items() for u, name in d['faculty']]
ALL_STUDENTS = [(u, name, branch, sem) for branch, d in BRANCHES.items()
                for u, name, sem in d['students']]

COMMENTS = [
    'Very clear notes, the examples helped me finish the assignment.',
    'Please add a few more practice questions from this unit.',
    'The summary at the top is perfect for last-minute revision.',
    'I revised this before the internal assessment, thank you!',
    'Could you upload the lab record format for this topic as well?',
    'The definitions are exam-ready. Bookmarked it.',
]
FEEDBACK = [
    'Good work. Presentation is neat; add diagrams and units next time.',
    'Well structured. Explain your method in the viva.',
    'Correct approach. Watch significant figures and assumptions.',
    'Excellent effort. Keep the same consistency in the next assignment.',
    'Good, but cite the references and standards you used.',
]


def _utc_at(days_ago, hour_ist=10, minute=0):
    local = datetime.combine(tzutil.local_today() - timedelta(days=days_ago),
                             time(hour_ist, minute))
    return tzutil.wall_to_utc_naive(local)


def _slug(title):
    return ''.join(c if c.isalnum() else '-' for c in title.lower()).strip('-')[:60]


def _write_file(folder, filename, text):
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, filename)
    if not os.path.exists(path):
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)


def note_body(subject_name, overview, concepts):
    """Original study-note text for three concepts of one subject."""
    sentences = [overview]
    for term, definition in concepts:
        sentences.append(f'{term} refers to {definition}.')
        sentences.append(
            f'In examinations, {term.lower()} is best answered with a definition, '
            f'a labelled diagram or example, and one practical application.')
    sentences.append(
        f'Together, these ideas form the core of {subject_name} and connect directly '
        f'to the laboratory work, assignments and previous question papers for this subject.')
    sentences.append(
        'Revise by writing each definition from memory, solving one numerical or '
        'design problem, and ticking the matching Important Topic when confident.')
    return ' '.join(sentences)


def timetable_plan(branch, data):
    """Deterministic weekly periods: (semester, day, start, end, subject, kind, room, teacher)."""
    slots = [(time(9, 0), time(10, 0)), (time(10, 0), time(11, 0)),
             (time(11, 15), time(12, 15)), (time(14, 0), time(15, 0))]
    by_sem = {}
    for code, name, sem, fi, *_ in data['subjects']:
        by_sem.setdefault(sem, []).append((name, data['faculty'][fi][1]))
    plan = []
    for sem in (1, 3, 5):
        subjects = by_sem.get(sem, [])
        labels = []
        for name, teacher in subjects:
            labels += [(name, 'lecture', teacher), (name + ' Lab', 'lab', teacher)]
        if sem == 5:
            labels += [('Project Work', 'other', data['faculty'][0][1]),
                       ('Seminar', 'tutorial', data['faculty'][1][1])]
        for day in range(5):                      # Monday..Friday
            for si, (start, end) in enumerate(slots):
                name, kind, teacher = labels[(day * len(slots) + si) % len(labels)]
                plan.append((sem, day, start, end, name, kind,
                             f"{data['room']}-{sem}0{day + 1}", teacher))
    return plan


def seed_branch_content(upload_folder):
    """Insert/refresh content for IT, Electronics, Mechanical and Civil."""
    faculty_hash = generate_password_hash('faculty123')
    student_hash = generate_password_hash('student123')
    now = tzutil.local_naive_now()
    existing_users = {u.username: u for u in User.query.all()}
    existing_subjects = {s.code: s for s in Subject.query.filter(Subject.code.isnot(None)).all()}
    existing_notes = {n.title: n for n in Note.query.all()}
    existing_assignments = {a.title: a for a in Assignment.query.all()}
    existing_announcements = {a.title: a for a in Announcement.query.all()}
    existing_papers = {p.title: p for p in PreviousPaper.query.all()}
    existing_questions = {q.question: q for q in ImportantQuestion.query.all()}
    faculty_links = {(l.user_id, l.subject_id) for l in FacultySubject.query.all()}
    bookmarks = {(b.user_id, b.note_id) for b in Bookmark.query.all()}
    ratings = {(r.user_id, r.note_id) for r in Rating.query.all()}
    comments = {(c.user_id, c.note_id, c.content) for c in Comment.query.all()}
    preps = {(p.user_id, p.question_id) for p in QuestionPrep.query.all()}
    notifications = {(n.user_id, n.title): n for n in Notification.query.all()}

    for b_index, (branch, data) in enumerate(BRANCHES.items()):
        # ------------------------------------------------------------ people
        faculty, students = [], []
        for i, (username, display) in enumerate(data['faculty']):
            user = existing_users.get(username)
            if not user:
                user = User(username=username, email=f'{username}@campusnotes.edu',
                            full_name=display, role='faculty', branch=branch, semester=None,
                            password_hash=faculty_hash)
                db.session.add(user)
                db.session.flush()
                existing_users[username] = user
            user.created_at = _utc_at(27 - (b_index * 4 + i) % 24, 9 + i, (i * 13) % 60)
            faculty.append(user)
        for i, (username, display, sem) in enumerate(data['students']):
            user = existing_users.get(username)
            if not user:
                user = User(username=username, email=f'{username}@campusnotes.edu',
                            full_name=display, role='student', branch=branch, semester=sem,
                            password_hash=student_hash)
                db.session.add(user)
                db.session.flush()
                existing_users[username] = user
            user.created_at = _utc_at(26 - (b_index * 9 + i) % 24, 10 + i % 7, (i * 7) % 60)
            students.append(user)
        by_sem = {sem: [s for s in students if s.semester == sem] for sem in (1, 3, 5)}

        # ---------------------------------------------------------- subjects
        subjects, notes_by_subject = [], {}
        for s_index, (code, name, sem, fi, overview, titles, concepts, task) in enumerate(data['subjects']):
            sub = existing_subjects.get(code)
            if not sub:
                sub = Subject(name=name, code=code, branch=branch, semester=sem,
                              description=overview)
                db.session.add(sub)
                db.session.flush()
                existing_subjects[code] = sub
            subjects.append(sub)
            for teacher in {faculty[fi], faculty[(fi + 1) % len(faculty)]}:
                if (teacher.id, sub.id) not in faculty_links:
                    db.session.add(FacultySubject(user_id=teacher.id, subject_id=sub.id))
                    faculty_links.add((teacher.id, sub.id))

            # ---------------------------------------------------------- notes
            notes = []
            for n_index, title in enumerate(titles):
                body = note_body(name, overview, concepts[n_index * 3:(n_index + 1) * 3])
                filename = 'branch-' + _slug(title) + '.txt'
                _write_file(os.path.join(upload_folder, 'notes'), filename,
                            title + '\n\n' + body + '\n')
                note = existing_notes.get(title)
                if not note:
                    note = Note(title=title,
                                description=f'{name} ({code}) Semester {sem}: '
                                            + ', '.join(c[0] for c in concepts[n_index * 3:(n_index + 1) * 3]) + '.',
                                filename=filename, file_type='txt', file_size=len(body),
                                unit=f'Unit {n_index + 1}', subject_id=sub.id,
                                uploader_id=faculty[(fi + n_index) % len(faculty)].id,
                                branch=branch, semester=sem, is_approved=True,
                                extracted_text=body,
                                summary=ai_module.generate_summary(body),
                                important_topics=json.dumps(ai_module.identify_important_topics(body)),
                                exam_questions=json.dumps(ai_module.generate_exam_questions(body)))
                    db.session.add(note)
                    db.session.flush()
                    existing_notes[title] = note
                note.views = max(note.views or 0, 55 + (b_index * 31 + s_index * 17 + n_index * 43) % 220)
                note.downloads = max(note.downloads or 0, 10 + (s_index * 11 + n_index * 19) % 65)
                note.created_at = _utc_at(2 + (b_index * 5 + s_index * 3 + n_index * 7) % 24,
                                          9 + s_index, (n_index * 17) % 60)
                note.updated_at = note.created_at
                notes.append(note)
            notes_by_subject[code] = notes

            # ------------------------------------------------------ assignment
            a_title = f'{name} Assignment: {task.split(".")[0][:52]}'
            deadline = (now + timedelta(days=4 + s_index * 3 + b_index)).replace(
                hour=23, minute=59, second=0, microsecond=0)
            assignment = existing_assignments.get(a_title)
            if not assignment:
                assignment = Assignment(title=a_title, description=task, subject_id=sub.id,
                                        creator_id=faculty[fi].id, branch=branch,
                                        semester=sem, deadline=deadline,
                                        max_marks=20 if s_index % 2 else 15)
                db.session.add(assignment)
                db.session.flush()
                existing_assignments[a_title] = assignment
            elif assignment.deadline and assignment.deadline < now:
                assignment.deadline = deadline
            assignment.created_at = _utc_at(3 + s_index * 2 + b_index, 11, 15)
            for si, stu in enumerate(by_sem[sem]):
                if si == s_index % len(by_sem[sem]):
                    continue                      # one pending submission per assignment
                filename = f'branch-sub-{assignment.id}-{stu.username}.txt'
                _write_file(os.path.join(upload_folder, 'submissions'), filename,
                            f'{a_title}\nSubmitted by {stu.full_name} ({stu.username})\n')
                graded = (si + s_index) % 3 != 2
                row = Submission.query.filter_by(assignment_id=assignment.id,
                                                 student_id=stu.id).first()
                if not row:
                    row = Submission(assignment_id=assignment.id, student_id=stu.id,
                                     filename=filename)
                    db.session.add(row)
                row.submitted_at = _utc_at(1 + (si + s_index * 2 + b_index) % 15, 15 + si, (si * 9) % 60)
                row.status = 'graded' if graded else 'submitted'
                row.marks = (round(assignment.max_marks * (0.64 + ((si * 7 + s_index * 3) % 32) / 100), 1)
                             if graded else None)
                row.feedback = FEEDBACK[(si + s_index) % len(FEEDBACK)] if graded else None
                row.is_late = False

            # ----------------------------------------------------------- paper
            for p_index, exam_type in enumerate(('End-term', 'Mid-term')):
                if p_index and s_index % 2:
                    continue                      # 8 papers per branch, not 10
                p_title = f'{name} {exam_type} Question Paper 2025'
                questions = [f'Explain {c[0].lower()} with a neat diagram or example.'
                             for c in concepts[p_index * 3:(p_index + 1) * 3]]
                questions.append(f'Discuss the practical applications of {name.lower()} in industry.')
                text = p_title + '\n\n' + '\n'.join(
                    f'{j}. {q}' for j, q in enumerate(questions, 1)) + '\n'
                filename = 'branch-' + _slug(p_title) + '.txt'
                _write_file(os.path.join(upload_folder, 'papers'), filename, text)
                paper = existing_papers.get(p_title)
                if not paper:
                    paper = PreviousPaper(subject_id=sub.id, title=p_title, year=2025,
                                          exam_type=exam_type, filename=filename,
                                          file_type='txt', extracted_text=text,
                                          uploader_id=faculty[fi].id)
                    db.session.add(paper)
                    db.session.flush()
                    existing_papers[p_title] = paper
                paper.downloads = max(paper.downloads or 0, 16 + (s_index * 13 + p_index * 7) % 55)
                paper.created_at = _utc_at(4 + s_index * 2 + p_index, 12, 0)

            # ----------------------------------------------- important topics
            for q_index, (term, _definition) in enumerate((concepts[0], concepts[3])):
                question = f'Explain {term.lower()} in {name.lower()} with examples.'
                row = existing_questions.get(question)
                if not row:
                    row = ImportantQuestion(subject_id=sub.id, question=question,
                                            marks=10 if q_index == 0 else 7,
                                            hint=f'Start with the definition of {term.lower()}, '
                                                 'then give one worked example.',
                                            creator_id=faculty[fi].id)
                    db.session.add(row)
                    db.session.flush()
                    existing_questions[question] = row
                row.created_at = _utc_at(2 + s_index + q_index, 13, 0)
                for si, stu in enumerate(by_sem[sem]):
                    if (si + q_index) % 2 == 0 and (stu.id, row.id) not in preps:
                        db.session.add(QuestionPrep(user_id=stu.id, question_id=row.id))
                        preps.add((stu.id, row.id))
        db.session.flush()

        # ------------------------------------------------------ announcements
        for i, (title, fi, important, target, content) in enumerate(data['announcements']):
            row = existing_announcements.get(title)
            if not row:
                row = Announcement(title=title, content=content, author_id=faculty[fi].id,
                                   target_role=target, branch=branch, semester=None,
                                   is_important=important)
                db.session.add(row)
                db.session.flush()
                existing_announcements[title] = row
            row.created_at = _utc_at(1 + i * 3 + b_index, 10, 30)

        # ------------------------------------------------------------- doubts
        for i, (s_index, username, body, resolved, reply) in enumerate(data['doubts']):
            code = data['subjects'][s_index][0]
            note, author = notes_by_subject[code][i % 2], existing_users[username]
            doubt = Doubt.query.filter_by(note_id=note.id, body=body).first()
            if not doubt:
                doubt = Doubt(note_id=note.id, user_id=author.id, body=body,
                              is_resolved=resolved)
                db.session.add(doubt)
                db.session.flush()
            doubt.is_resolved = resolved
            doubt.created_at = _utc_at(1 + i * 2 + b_index, 16, 20)
            teacher = faculty[data['subjects'][s_index][3]]
            row = DoubtReply.query.filter_by(doubt_id=doubt.id, body=reply).first()
            if not row:
                row = DoubtReply(doubt_id=doubt.id, user_id=teacher.id, body=reply)
                db.session.add(row)
                db.session.flush()
            row.created_at = _utc_at(max(0, i * 2 + b_index - 1), 18, 5)

        # ------------------------------------------- engagement on own notes
        for si, stu in enumerate(students):
            own_notes = [n for code, notes in notes_by_subject.items()
                         if existing_subjects[code].semester == stu.semester
                         for n in notes]
            for ni, note in enumerate(own_notes):
                if (si + ni) % 2 == 0 and (stu.id, note.id) not in bookmarks:
                    db.session.add(Bookmark(user_id=stu.id, note_id=note.id,
                                            created_at=_utc_at(1 + (si + ni) % 14, 20, 0)))
                    bookmarks.add((stu.id, note.id))
                if (si + ni) % 3 != 2 and (stu.id, note.id) not in ratings:
                    db.session.add(Rating(user_id=stu.id, note_id=note.id,
                                          score=4 + (si + ni) % 2,
                                          created_at=_utc_at(1 + (si + ni) % 12, 19, 30)))
                    ratings.add((stu.id, note.id))
            note = own_notes[si % len(own_notes)]
            body = COMMENTS[(si + b_index) % len(COMMENTS)]
            if (stu.id, note.id, body) not in comments:
                db.session.add(Comment(note_id=note.id, user_id=stu.id, content=body,
                                       created_at=_utc_at(1 + si % 15, 21, 10)))
                comments.add((stu.id, note.id, body))

        # ------------------------------------------------------- notifications
        for si, stu in enumerate(students):
            for title, message, link, days in [
                    (f'{branch} assignment graded', 'Your recent assignment submission has been '
                     'graded. Open Assignments to see marks and feedback.', '/assignments', 1),
                    (f'New {branch} notes uploaded', f'Fresh notes were uploaded for your '
                     f'Semester {stu.semester} subjects.', '/notes', 3),
                    (f'{branch} Important Topics updated', 'Faculty marked likely-exam topics '
                     'for your subjects. Tick them off as you prepare.', '/important-questions', 5)]:
                row = notifications.get((stu.id, title))
                if not row:
                    row = Notification(user_id=stu.id, title=title, message=message, link=link)
                    db.session.add(row)
                    db.session.flush()
                    notifications[(stu.id, title)] = row
                row.created_at = _utc_at(days + si % 3, 8, 45)
                row.is_read = days > 1
        for fi, fac in enumerate(faculty):
            for title, message, link, days in [
                    (f'New {branch} submissions to grade', 'Students submitted work for your '
                     'assignments. Open Assignments to review and grade.', '/assignments', 1),
                    (f'{branch} doubt awaiting reply', 'A student doubt on your note is '
                     'waiting for an answer.', '/doubts', 2)]:
                row = notifications.get((fac.id, title))
                if not row:
                    row = Notification(user_id=fac.id, title=title, message=message, link=link)
                    db.session.add(row)
                    db.session.flush()
                    notifications[(fac.id, title)] = row
                row.created_at = _utc_at(days + fi % 2, 9, 15)
                row.is_read = days > 1

        # ---------------------------------------------------------- timetable
        occupied = {(e.semester, e.day, e.start_time): e.subject
                    for e in TimetableEntry.query.filter_by(branch=branch).all()}
        for sem, day, start, end, subject, kind, room, teacher in timetable_plan(branch, data):
            key = (sem, day, start)
            if key in occupied:
                continue                          # never create an overlapping period
            db.session.add(TimetableEntry(
                branch=branch, semester=sem, day=day, start_time=start, end_time=end,
                subject=subject, kind=kind, room=room, teacher=teacher,
                reminder='Bring your notebook and previous class work.',
                created_by=faculty[0].id, created_at=_utc_at(20, 9, 0)))
            occupied[key] = subject
        db.session.flush()

        # ------------------------------------------ exam prep / study activity
        for si, stu in enumerate(students):
            own_subjects = [s for s in subjects if s.semester == stu.semester]
            own_notes = [n for s in own_subjects for n in notes_by_subject[s.code]]
            if not PlanSettings.query.filter_by(user_id=stu.id).first():
                db.session.add(PlanSettings(user_id=stu.id,
                                            daily_hours=2.0 + (si % 3) * 0.5, rest_weekday=6))
            exam_names = [(s.name, s) for s in own_subjects]
            if len(exam_names) < 2:
                exam_names.append((own_subjects[0].name + ' Lab', own_subjects[0]))
            exams = []
            for ei, (exam_name, sub) in enumerate(exam_names[:2]):
                exam_date = tzutil.local_today() + timedelta(days=9 + ei * 5 + si % 4)
                exam = ExamSubject.query.filter_by(user_id=stu.id, name=exam_name).first()
                if not exam:
                    exam = ExamSubject(user_id=stu.id, subject_id=sub.id, name=exam_name,
                                       exam_date=exam_date, difficulty=1 + (si + ei) % 3)
                    db.session.add(exam)
                    db.session.flush()
                elif exam.exam_date < tzutil.local_today():
                    exam.exam_date = exam_date
                exams.append(exam)
                for pos, item in enumerate(['Unit 1 core concepts', 'Unit 2 core concepts',
                                            'Practice questions', 'Previous paper revision',
                                            'Mock test and focus-area review']):
                    if not SyllabusItem.query.filter_by(exam_id=exam.id, title=item).first():
                        db.session.add(SyllabusItem(exam_id=exam.id, title=item,
                                                    done=pos < 2 + (si + ei) % 3,
                                                    position=pos))
            for offset, done in [(6, True), (4, True), (2, True), (1, True),
                                 (0, si % 2 == 0), (-1, False), (-3, False)]:
                exam = exams[abs(offset) % len(exams)]
                topic = f'{exam.name} revision block'
                day = tzutil.local_today() - timedelta(days=offset)
                if not StudySession.query.filter_by(user_id=stu.id, date=day, topic=topic).first():
                    db.session.add(StudySession(user_id=stu.id, exam_id=exam.id, date=day,
                                                minutes=45 + (si % 3) * 15, topic=topic,
                                                kind='revision' if offset % 2 else 'study',
                                                done=done))
            for ci in range(4):
                note = own_notes[(si + ci) % len(own_notes)]
                key = f'branch-{note.id}-{ci}'[:24]
                if not FlashcardReview.query.filter_by(user_id=stu.id, note_id=note.id,
                                                       card_key=key).first():
                    db.session.add(FlashcardReview(
                        user_id=stu.id, note_id=note.id, card_key=key,
                        question=f'What is the key idea of “{note.title}”?',
                        answer=(note.summary or note.description or note.title)[:300],
                        box=ci % 3, reps=1 + ci % 4,
                        due_date=tzutil.local_today() + timedelta(days=ci % 3)))
            for offset in (0, 1, 3, 6, 10):
                when = _utc_at(offset, 19, 0)
                score = 6 + (si + offset + b_index) % 5
                if not QuizAttempt.query.filter_by(user_id=stu.id, created_at=when,
                                                   score=score, total=10).first():
                    db.session.add(QuizAttempt(
                        user_id=stu.id, note_id=own_notes[(si + offset) % len(own_notes)].id,
                        score=score, total=10, created_at=when))
            topics = [c[0] for s in data['subjects'] if s[2] == stu.semester
                      for c in s[6]]
            for ti, topic in enumerate(topics[:8]):
                when = _utc_at(1 + (ti + si) % 12, 19, 30)
                correct = (si + ti) % 4 != 0
                if not QuizAnswer.query.filter_by(user_id=stu.id, topic=topic,
                                                  created_at=when, correct=correct).first():
                    db.session.add(QuizAnswer(
                        user_id=stu.id, note_id=own_notes[ti % len(own_notes)].id,
                        topic=topic, correct=correct, created_at=when))
            if FocusSession.query.filter_by(user_id=stu.id).count() < 40:
                for offset in (0, 1, 2, 4, 7, 10, 14, 18):
                    when = _utc_at(offset, 20, 0)
                    minutes = 25 + ((si + offset) % 4) * 15
                    if not FocusSession.query.filter_by(user_id=stu.id, created_at=when,
                                                        minutes=minutes).first():
                        db.session.add(FocusSession(user_id=stu.id, minutes=minutes,
                                                    source='timer', created_at=when))
        db.session.commit()
