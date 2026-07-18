package config

import (
	"os"

	"github.com/Dtunder/sonu-cli-advanced/pkg/models"
	"gopkg.in/yaml.v3"
)

type DelegationConfig struct {
	Rules []models.DelegationRule `yaml:"rules"`
}

func LoadDelegationRules(filepath string) (*DelegationConfig, error) {
	data, err := os.ReadFile(filepath)
	if err != nil {
		return nil, err
	}

	var config DelegationConfig
	err = yaml.Unmarshal(data, &config)
	if err != nil {
		return nil, err
	}

	return &config, nil
}

func SaveDelegationRules(filepath string, config *DelegationConfig) error {
	data, err := yaml.Marshal(config)
	if err != nil {
		return err
	}

	return os.WriteFile(filepath, data, 0644)
}
