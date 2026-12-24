"""Optional Premium design brief. Assembly and publication stay shared."""

from .agent import BRIEF

GUIDANCE = """Choose the display scale from the silhouette and focal details. Keep that scale and richness while using fewer pieces for the same geometry. For each uninterrupted region of one color, prefer the largest well-fitting part that preserves the contour, attachment points and insertion path. Span broad surfaces with long or wide plates, use full-height bricks in solid runs, and look for curved shells, arches, wedges or panels that capture a whole sweep. Stagger seams and bridge supports. Use small pieces where they earn their place through shaping, articulation, texture or color changes. Leave hidden interiors hollow with strong cross-bracing where practical. Let the piece count follow the design."""

# Replace only the default piece-count suggestion. User constraints are
# supplied separately in the build request and remain in force.
SYSTEM_BRIEF = BRIEF.replace(" (often 1000–2000 pieces for a detailed display)", "") + "\n" + GUIDANCE
