package models

type DelegationRule struct {
	ID          string   `yaml:"id"`
	Description string   `yaml:"description"`
	Conditions  []string `yaml:"conditions"`
	Action      string   `yaml:"action"`
}
